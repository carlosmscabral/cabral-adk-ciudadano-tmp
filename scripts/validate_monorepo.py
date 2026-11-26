#!/usr/bin/env python3
"""Multi-agent Level-1 (L1) monorepo validator for packs/adk (ADR-001 / ADR-002 / ADR-014).

Discovers the root ADR-014 scaffold and every independent ADK agent under `agents/<slug>/`
and verifies:
1. AI instruction file parity (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md` byte-identical).
2. Modular ADK package layout and `app/agent.py` <= 250 lines.
3. Non-root Dockerfile contract (final `USER appuser`, `uvicorn app.fast_api_app:app`,
   and zero static credentials or embedded GCP service account keys).
4. Gemini Enterprise `ge_manifest.json` schema validation via `/opt/adk-factory/ge_export.py`
   (with built-in schema validation fallback when running outside the factory container) and
   `export_mode == "agent_engine"` for all `agents/<slug>/` agents.
5. Isolated offline `pytest -q` execution per agent (`cwd=agent_dir`, scrubbed credentials,
   clean `PYTHONPATH` to prevent `app` module collisions in `sys.modules`).
"""
from __future__ import annotations

import argparse
import ast
import dataclasses
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from typing import Any

MAX_AGENT_PY_LINES = 250
AI_INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
DEFAULT_GE_EXPORT_SCRIPT = pathlib.Path(
    os.environ.get("GE_EXPORT_SCRIPT", "/opt/adk-factory/ge_export.py")
)
NESTED_VALIDATE_ENV = "ADK_MONOREPO_VALIDATE_ACTIVE"

REQUIRED_FILES = (
    "app/__init__.py",
    "app/agent.py",
    "app/config.py",
    "app/prompts.py",
    "app/tools.py",
    "app/fast_api_app.py",
    "pyproject.toml",
    "agents-cli-manifest.yaml",
    "ge_manifest.json",
    "Dockerfile",
)

REQUIRED_DIRS = (
    "app/app_utils",
    "tests",
    "evals",
)

PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,30}$")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
APP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,80}$")
ASSISTANT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
REASONING_ENGINE_RE = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[A-Za-z0-9-]+$"
)
AUTH_RESOURCE_RE = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/authorizations/[A-Za-z0-9_-]+$"
)
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
VALID_GE_LOCATIONS = ("global", "us", "eu")

DOCKERFILE_CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key_block",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    ),
    (
        "embedded_service_account_json",
        re.compile(r'"type"\s*:\s*"service_account"'),
    ),
    (
        "google_application_credentials",
        re.compile(r"\bGOOGLE_APPLICATION_CREDENTIALS\b"),
    ),
    (
        "google_api_key",
        re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
    ),
    (
        "google_oauth_token",
        re.compile(r"\bya29\.[0-9A-Za-z\-_]+\b"),
    ),
    (
        "github_token",
        re.compile(r"\bgh[po]_[0-9A-Za-z]{36}\b"),
    ),
    (
        "copied_credential_json",
        re.compile(
            r"^\s*(?:COPY|ADD)\s+.*\b(?:service[-_]?account|credentials|sa[-_]?key|keyfile|gcp[-_]?key)[^\s]*\.json\b",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
)

UVICORN_SHELL_RE = re.compile(r"\buvicorn\s+app\.fast_api_app:app\b")
UVICORN_EXEC_RE = re.compile(r'"uvicorn"\s*,\s*"app\.fast_api_app:app"')


@dataclasses.dataclass(frozen=True)
class AgentTarget:
    """Represents either the root ADK scaffold or a discovered `agents/<slug>/` directory."""

    name: str
    path: pathlib.Path
    is_root: bool
    slug: str | None = None


@dataclasses.dataclass
class ValidationReport:
    """Aggregated result of a multi-agent L1 monorepo validation run."""

    repo_root: pathlib.Path
    targets_checked: list[str] = dataclasses.field(default_factory=list)
    errors: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Returns True only when zero validation errors were recorded."""
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        """Serializes the report to a JSON-friendly dictionary."""
        return {
            "ok": self.ok,
            "repo_root": str(self.repo_root),
            "targets_checked": list(self.targets_checked),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def discover_agent_targets(repo_root: pathlib.Path) -> list[AgentTarget]:
    """Discovers the root scaffold and every non-hidden directory under `agents/<slug>/`."""
    resolved_root = repo_root.resolve()
    targets: list[AgentTarget] = [
        AgentTarget(name="root", path=resolved_root, is_root=True, slug=None)
    ]
    agents_dir = resolved_root / "agents"
    if agents_dir.is_dir():
        for entry in sorted(agents_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            targets.append(
                AgentTarget(
                    name=f"agents/{entry.name}",
                    path=entry,
                    is_root=False,
                    slug=entry.name,
                )
            )
    return targets


def validate_ai_instruction_parity(repo_root: pathlib.Path) -> list[str]:
    """Verifies AGENTS.md, CLAUDE.md, and GEMINI.md exist and are byte-identical."""
    errors: list[str] = []
    contents: dict[str, bytes] = {}
    for filename in AI_INSTRUCTION_FILES:
        path = repo_root / filename
        if not path.is_file():
            errors.append(f"AI instruction parity: missing required file '{filename}'.")
        else:
            contents[filename] = path.read_bytes()
    if errors:
        return errors

    baseline_name = AI_INSTRUCTION_FILES[0]
    baseline_bytes = contents[baseline_name]
    for filename in AI_INSTRUCTION_FILES[1:]:
        if contents[filename] != baseline_bytes:
            errors.append(
                f"AI instruction parity: '{filename}' diverges from '{baseline_name}'."
            )
    return errors


def validate_agent_structure(target: AgentTarget) -> list[str]:
    """Verifies required ADR-014 files/directories, slug convention, and `app/agent.py` <= 250 lines."""
    errors: list[str] = []
    prefix = f"[{target.name}]"

    if not target.is_root and target.slug is not None and not SLUG_RE.match(target.slug):
        errors.append(
            f"{prefix} Invalid agent slug '{target.slug}': expected lowercase kebab-case matching {SLUG_RE.pattern}."
        )

    for rel_file in REQUIRED_FILES:
        if not (target.path / rel_file).is_file():
            errors.append(f"{prefix} Missing required file: {rel_file}")

    for rel_dir in REQUIRED_DIRS:
        if not (target.path / rel_dir).is_dir():
            errors.append(f"{prefix} Missing required directory: {rel_dir}/")

    agent_py = target.path / "app" / "agent.py"
    if agent_py.is_file():
        source = agent_py.read_text(encoding="utf-8")
        line_count = len(source.splitlines())
        if line_count > MAX_AGENT_PY_LINES:
            errors.append(
                f"{prefix} app/agent.py has {line_count} lines (limit is <= {MAX_AGENT_PY_LINES})."
            )
        try:
            ast.parse(source, filename=str(agent_py))
        except SyntaxError as exc:
            errors.append(f"{prefix} app/agent.py syntax error: {exc}")

    return errors


def _parse_dockerfile_instructions(raw_text: str) -> list[str]:
    """Parses logical Dockerfile instructions, joining backslash continuations and skipping comments."""
    instructions: list[str] = []
    buffer: list[str] = []
    for raw_line in raw_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if not buffer and stripped.startswith("#"):
            continue
        if stripped.startswith("#") and buffer:
            # Dockerfile allows comments between continued lines.
            continue
        if stripped.endswith("\\"):
            buffer.append(stripped[:-1].rstrip())
        else:
            buffer.append(stripped)
            instructions.append(" ".join(part for part in buffer if part))
            buffer.clear()
    if buffer:
        instructions.append(" ".join(part for part in buffer if part))
    return instructions


def validate_dockerfile(dockerfile_path: pathlib.Path) -> list[str]:
    """Verifies final stage non-root `USER appuser`, `uvicorn app.fast_api_app:app`, and zero static creds."""
    if not dockerfile_path.is_file():
        return [f"Missing Dockerfile: {dockerfile_path}"]

    raw_text = dockerfile_path.read_text(encoding="utf-8")
    instructions = _parse_dockerfile_instructions(raw_text)
    errors: list[str] = []

    stages: list[list[str]] = []
    for instr in instructions:
        if instr.upper().startswith("FROM "):
            stages.append([instr])
        elif stages:
            stages[-1].append(instr)

    if not stages:
        errors.append("Dockerfile missing FROM instruction.")
    else:
        final_stage = stages[-1]
        users = [
            instr.split(None, 1)[1].strip()
            for instr in final_stage
            if instr.upper().startswith("USER ") and len(instr.split(None, 1)) > 1
        ]
        if not users:
            errors.append(
                "Final Dockerfile stage must declare literal non-root `USER appuser`."
            )
        else:
            final_user = users[-1]
            user_part = final_user.split(":", 1)[0].strip()
            if "$" in final_user:
                errors.append(
                    f"Final Dockerfile USER '{final_user}' must be literal 'appuser', not a variable."
                )
            elif user_part.lower() in ("root", "0", ""):
                errors.append(
                    f"Final Dockerfile stage must end with non-root USER 'appuser', got '{final_user}'."
                )
            elif user_part != "appuser":
                errors.append(
                    f"Final Dockerfile stage must end with USER 'appuser', got '{final_user}'."
                )

        cmd_lines = [
            instr
            for instr in final_stage
            if instr.upper().startswith(("CMD ", "CMD[", "ENTRYPOINT ", "ENTRYPOINT["))
        ]
        if not cmd_lines:
            errors.append("Final Dockerfile stage missing CMD or ENTRYPOINT instruction.")
        else:
            cmd_blob = "\n".join(cmd_lines)
            if not (
                UVICORN_SHELL_RE.search(cmd_blob) or UVICORN_EXEC_RE.search(cmd_blob)
            ):
                errors.append(
                    "Final Dockerfile stage CMD/ENTRYPOINT must invoke `uvicorn app.fast_api_app:app`."
                )

    non_comment_text = "\n".join(instructions)
    for pattern_name, pattern in DOCKERFILE_CREDENTIAL_PATTERNS:
        target_text = (
            raw_text
            if pattern_name in ("private_key_block", "embedded_service_account_json")
            else non_comment_text
        )
        if pattern.search(target_text):
            errors.append(
                f"Dockerfile contains forbidden static credential pattern '{pattern_name}'."
            )

    return errors


def _validate_ge_manifest_builtin(spec: Any) -> list[str]:
    """Built-in structural validation matching `/opt/gcp-fde/schemas/ge-export.schema.json`."""
    errors: list[str] = []
    if not isinstance(spec, dict):
        return ["ge_manifest.json must contain a JSON object."]

    allowed_top_keys = {
        "schema_version",
        "export_mode",
        "display_name",
        "description",
        "icon_uri",
        "gemini_enterprise",
        "agent_engine",
        "a2a",
        "tool_authorizations",
        "agent_authorization",
    }
    extra_top = sorted(set(spec.keys()) - allowed_top_keys)
    if extra_top:
        errors.append(f"Unexpected top-level keys in ge_manifest.json: {', '.join(extra_top)}.")

    if spec.get("schema_version") != "1":
        errors.append("schema_version must be '1'.")

    mode = spec.get("export_mode")
    if mode not in ("agent_engine", "a2a"):
        errors.append(f"export_mode must be 'agent_engine' or 'a2a', got {mode!r}.")

    display_name = spec.get("display_name")
    if not isinstance(display_name, str) or not (2 <= len(display_name) <= 120):
        errors.append("display_name must be a string between 2 and 120 characters.")

    description = spec.get("description")
    if not isinstance(description, str) or not (5 <= len(description) <= 500):
        errors.append("description must be a string between 5 and 500 characters.")

    if "icon_uri" in spec and (
        not isinstance(spec["icon_uri"], str) or not spec["icon_uri"].startswith("https://")
    ):
        errors.append("icon_uri must be an https:// URL string.")

    ge = spec.get("gemini_enterprise")
    loc = ""
    if not isinstance(ge, dict):
        errors.append("gemini_enterprise must be a JSON object.")
    else:
        allowed_ge_keys = {
            "project_id",
            "location",
            "endpoint_location",
            "app_id",
            "assistant_id",
        }
        extra_ge = sorted(set(ge.keys()) - allowed_ge_keys)
        if extra_ge:
            errors.append(f"Unexpected gemini_enterprise keys: {', '.join(extra_ge)}.")
        project_id = ge.get("project_id")
        if not isinstance(project_id, str) or not PROJECT_ID_RE.match(project_id):
            errors.append("gemini_enterprise.project_id must be a valid GCP project ID.")
        loc = str(ge.get("location") or "")
        if loc not in VALID_GE_LOCATIONS:
            errors.append(
                f"gemini_enterprise.location must be one of {VALID_GE_LOCATIONS}, got {ge.get('location')!r}."
            )
        ep_loc = ge.get("endpoint_location")
        if ep_loc is not None:
            if ep_loc not in VALID_GE_LOCATIONS:
                errors.append(
                    f"gemini_enterprise.endpoint_location must be one of {VALID_GE_LOCATIONS}."
                )
            elif loc and ep_loc != loc:
                errors.append(
                    f"endpoint_location '{ep_loc}' must match gemini_enterprise.location '{loc}'."
                )
        app_id = ge.get("app_id")
        if not isinstance(app_id, str) or not APP_ID_RE.match(app_id):
            errors.append("gemini_enterprise.app_id must match ^[A-Za-z0-9_-]{2,80}$.")
        if "assistant_id" in ge:
            assistant_id = ge["assistant_id"]
            if not isinstance(assistant_id, str) or not ASSISTANT_ID_RE.match(assistant_id):
                errors.append("gemini_enterprise.assistant_id must match ^[A-Za-z0-9_-]{1,64}$.")

    if "tool_authorizations" in spec:
        tool_auths = spec["tool_authorizations"]
        if not isinstance(tool_auths, list) or not all(
            isinstance(item, str) and AUTH_RESOURCE_RE.match(item) for item in tool_auths
        ):
            errors.append("tool_authorizations must be a list of valid authorization resource paths.")

    if "agent_authorization" in spec:
        agent_auth = spec["agent_authorization"]
        if not isinstance(agent_auth, str) or not AUTH_RESOURCE_RE.match(agent_auth):
            errors.append("agent_authorization must be a valid authorization resource path.")

    if mode == "agent_engine":
        if "agent_authorization" in spec:
            errors.append("agent_authorization is not allowed when export_mode is 'agent_engine'.")
        ae = spec.get("agent_engine")
        if not isinstance(ae, dict):
            errors.append("agent_engine object is required when export_mode is 'agent_engine'.")
        else:
            extra_ae = sorted(set(ae.keys()) - {"reasoning_engine_resource"})
            if extra_ae:
                errors.append(f"Unexpected agent_engine keys: {', '.join(extra_ae)}.")
            re_res = ae.get("reasoning_engine_resource")
            if not isinstance(re_res, str) or not REASONING_ENGINE_RE.match(re_res):
                errors.append(
                    "agent_engine.reasoning_engine_resource must match "
                    "'projects/<project>/locations/<region>/reasoningEngines/<id>'."
                )
            elif loc in ("us", "eu"):
                engine_region = re_res.split("/locations/", 1)[1].split("/", 1)[0]
                if loc == "us" and not engine_region.startswith("us-"):
                    errors.append(
                        f"GE location 'us' requires a 'us-*' ReasoningEngine region, got '{engine_region}'."
                    )
                if loc == "eu" and not engine_region.startswith("europe-"):
                    errors.append(
                        f"GE location 'eu' requires an 'europe-*' ReasoningEngine region, got '{engine_region}'."
                    )
    elif mode == "a2a":
        if spec.get("tool_authorizations"):
            errors.append("tool_authorizations must be empty when export_mode is 'a2a'.")
        a2a = spec.get("a2a")
        if not isinstance(a2a, dict):
            errors.append("a2a object is required when export_mode is 'a2a'.")
        else:
            if not isinstance(a2a.get("url"), str) or not a2a["url"].startswith("https://"):
                errors.append("a2a.url must be an https:// URL.")
            for ver_key in ("protocol_version", "version"):
                if not isinstance(a2a.get(ver_key), str) or not SEMVER_RE.match(a2a[ver_key]):
                    errors.append(f"a2a.{ver_key} must be a semantic version (X.Y.Z).")
            for modes_key in ("default_input_modes", "default_output_modes"):
                modes = a2a.get(modes_key)
                if not isinstance(modes, list) or not modes or not all(
                    isinstance(m, str) and m for m in modes
                ):
                    errors.append(f"a2a.{modes_key} must be a non-empty list of strings.")
            skills = a2a.get("skills")
            if not isinstance(skills, list) or not skills:
                errors.append("a2a.skills must be a non-empty list.")
            else:
                for idx, skill in enumerate(skills):
                    if not isinstance(skill, dict):
                        errors.append(f"a2a.skills[{idx}] must be an object.")
                        continue
                    for req_k in ("id", "name", "description"):
                        if not isinstance(skill.get(req_k), str) or not skill[req_k]:
                            errors.append(f"a2a.skills[{idx}].{req_k} must be a non-empty string.")
                    tags = skill.get("tags")
                    if not isinstance(tags, list) or not tags or not all(
                        isinstance(t, str) and t for t in tags
                    ):
                        errors.append(f"a2a.skills[{idx}].tags must be a non-empty list of strings.")

    return errors


def validate_ge_manifest(
    manifest_path: pathlib.Path,
    *,
    require_agent_engine: bool = False,
    ge_export_script: pathlib.Path | None = DEFAULT_GE_EXPORT_SCRIPT,
    require_ge_export_script: bool = False,
) -> tuple[list[str], list[str]]:
    """Validates `ge_manifest.json` via `/opt/adk-factory/ge_export.py` plus ADR-002 policy checks."""
    errors: list[str] = []
    warnings: list[str] = []

    if not manifest_path.is_file():
        return [f"Missing ge_manifest.json: {manifest_path}"], warnings

    try:
        spec = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Invalid JSON in {manifest_path}: {exc}"], warnings

    if not isinstance(spec, dict):
        return [f"{manifest_path} must contain a JSON object."], warnings

    if require_agent_engine and spec.get("export_mode") != "agent_engine":
        errors.append(
            f"agents/<slug>/ ge_manifest.json must use export_mode='agent_engine' (ADR-002), "
            f"got {spec.get('export_mode')!r}."
        )

    if ge_export_script is not None and ge_export_script.is_file():
        proc = subprocess.run(
            [sys.executable, str(ge_export_script), "validate", "--manifest", str(manifest_path)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
            errors.append(f"ge_export.py validate failed for {manifest_path}: {detail}")
    else:
        if require_ge_export_script:
            errors.append(
                f"Required ge_export.py script not found at '{ge_export_script}'."
            )
        else:
            warnings.append(
                f"ge_export.py not found at '{ge_export_script}'; used built-in schema validation fallback."
            )
        errors.extend(_validate_ge_manifest_builtin(spec))

    return errors, warnings


def _scrubbed_offline_env(tmp_home: str, extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Builds a credential-scrubbed subprocess environment with clean PYTHONPATH."""
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": tmp_home,
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "GOOGLE_APPLICATION_CREDENTIALS": "/dev/null",
        "GCE_METADATA_HOST": "127.0.0.1:1",
    }
    for passthrough in ("VIRTUAL_ENV", "SSL_CERT_FILE", "SSL_CERT_DIR"):
        if os.environ.get(passthrough):
            env[passthrough] = os.environ[passthrough]
    if extra_env:
        env.update(extra_env)
    return env


def run_isolated_pytest(
    target_dir: pathlib.Path,
    *,
    extra_env: dict[str, str] | None = None,
    timeout: int = 180,
) -> list[str]:
    """Runs `pytest -q` inside `target_dir` in an isolated subprocess with clean PYTHONPATH."""
    tests_dir = target_dir / "tests"
    if not tests_dir.is_dir():
        return [f"Missing tests/ directory in {target_dir}."]

    with tempfile.TemporaryDirectory(prefix="adk-monorepo-pytest-") as tmp_home:
        env = _scrubbed_offline_env(tmp_home, extra_env=extra_env)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                cwd=str(target_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return [f"pytest timed out after {timeout}s in {target_dir}."]

    if proc.returncode != 0:
        output = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        return [
            f"pytest failed in {target_dir} (exit code {proc.returncode}): {output}"
        ]
    return []


def validate_monorepo(
    repo_root: pathlib.Path,
    *,
    run_root_pytest: bool = True,
    run_agent_pytest: bool = True,
    ge_export_script: pathlib.Path | None = DEFAULT_GE_EXPORT_SCRIPT,
    require_ge_export_script: bool = False,
) -> ValidationReport:
    """Runs all Level-1 monorepo validations across root and every `agents/<slug>/` directory."""
    resolved_root = repo_root.resolve()
    report = ValidationReport(repo_root=resolved_root)

    report.errors.extend(validate_ai_instruction_parity(resolved_root))

    targets = discover_agent_targets(resolved_root)
    for target in targets:
        report.targets_checked.append(target.name)

        report.errors.extend(validate_agent_structure(target))

        dockerfile_path = target.path / "Dockerfile"
        if dockerfile_path.is_file():
            for err in validate_dockerfile(dockerfile_path):
                report.errors.append(f"[{target.name}] {err}")

        manifest_path = target.path / "ge_manifest.json"
        if manifest_path.is_file():
            ge_errs, ge_warns = validate_ge_manifest(
                manifest_path,
                require_agent_engine=not target.is_root,
                ge_export_script=ge_export_script,
                require_ge_export_script=require_ge_export_script,
            )
            for err in ge_errs:
                report.errors.append(f"[{target.name}] {err}")
            for warn in ge_warns:
                report.warnings.append(f"[{target.name}] {warn}")

        if target.is_root and run_root_pytest:
            for err in run_isolated_pytest(
                target.path,
                extra_env={NESTED_VALIDATE_ENV: "1"},
            ):
                report.errors.append(f"[{target.name}] {err}")
        elif not target.is_root and run_agent_pytest:
            for err in run_isolated_pytest(target.path):
                report.errors.append(f"[{target.name}] {err}")

    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parses CLI flags for the multi-agent monorepo L1 validator."""
    default_root = pathlib.Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Validate root ADR-014 scaffold and every agents/<slug>/ ADK agent."
    )
    parser.add_argument(
        "--repo-root",
        type=pathlib.Path,
        default=default_root,
        help="Path to repository root (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--skip-root-pytest",
        action="store_true",
        help="Skip running root pytest (useful when invoked from inside root pytest).",
    )
    parser.add_argument(
        "--skip-agent-pytest",
        action="store_true",
        help="Skip running isolated pytest inside each agents/<slug>/ directory.",
    )
    parser.add_argument(
        "--ge-export-script",
        type=pathlib.Path,
        default=DEFAULT_GE_EXPORT_SCRIPT,
        help="Path to ge_export.py validator (defaults to /opt/adk-factory/ge_export.py).",
    )
    parser.add_argument(
        "--require-ge-export-script",
        action="store_true",
        help="Fail closed if --ge-export-script does not exist instead of using built-in fallback.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit validation report as JSON.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning 0 when all checks pass and 1 on any failure."""
    args = parse_args(argv)
    report = validate_monorepo(
        args.repo_root,
        run_root_pytest=not args.skip_root_pytest,
        run_agent_pytest=not args.skip_agent_pytest,
        ge_export_script=args.ge_export_script,
        require_ge_export_script=args.require_ge_export_script,
    )

    if args.json_output:
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.ok else 1

    for warn in report.warnings:
        print(f"WARNING: {warn}", file=sys.stderr)

    if report.ok:
        targets_str = ", ".join(report.targets_checked)
        print(f"MONOREPO L1 OK ({len(report.targets_checked)} target(s): {targets_str})")
        return 0

    for err in report.errors:
        print(f"MONOREPO L1 ERROR: {err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
