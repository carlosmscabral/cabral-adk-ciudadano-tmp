#!/usr/bin/env python3
"""Multi-agent Level-1 (L1) monorepo validator for packs/adk (ADR-001 / ADR-002 / ADR-014).

Discovers the root ADR-014 scaffold and every independent ADK agent under `agents/<slug>/`
and verifies:
1. AI instruction file parity (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md` byte-identical).
2. Modular ADK package layout, symlink/prohibited-file guards (no `deployment/terraform/`,
   no static `agent.json`, no `.factory/verdicts/`, no symlinks), and `app/agent.py` <= 250 lines.
3. Non-root Dockerfile contract (final `USER appuser` with non-root GID, last `CMD`/`ENTRYPOINT`
   invoking `uvicorn app.fast_api_app:app`, read-only `/code` without `chown /code`, and zero
   static credentials or embedded GCP service account keys).
4. Static `EVAL-01`/`EVAL-02`/`EVAL-03` prompt & docstring hygiene checks (zero `{`/`}` template
   braces in `SYSTEM_INSTRUCTION`/`AGENT_DESCRIPTION`, evalset tool/canonical-argument parity with
   `app/tools.py`, and explicit zero-tool PII refusal, stop-after-error, and always-invoke rules).
5. Per-agent static Zero-PII and zero-secret scan across `app/`, `tests/`, `evals/`,
   `ge_manifest.json`, and `README.md`.
6. `pyproject.toml` pytest config hygiene (no unused `asyncio_default_fixture_loop_scope`
   causing `PytestConfigWarning`).
7. Gemini Enterprise `ge_manifest.json` schema validation via `/opt/adk-factory/ge_export.py`
   under a credential-scrubbed offline environment (with built-in schema validation fallback)
   and `export_mode == "agent_engine"` for all `agents/<slug>/` agents.
8. Isolated offline `pytest -q -W error::pytest.PytestConfigWarning` execution per agent
   (`cwd=agent_dir`, scrubbed credentials, clean `PYTHONPATH`).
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
import tomllib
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

LIVE_REQUIRED_FILES = (
    "app/live_ws.py",
    "app/auth.py",
    "app/app_utils/a2a.py",
    "app/static/index.html",
    "app/static/app.js",
    "app/static/pcm-capture-worklet.js",
    "app/static/pcm-playback-worklet.js",
    "app/static/styles.css",
    "uv.lock",
)

NODE_FORBIDDEN_FILES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
    }
)
NODE_DOCKERFILE_RE = re.compile(
    r"^\s*FROM\s+[^\n]*\bnode\b|\b(?:npm|npx|yarn|pnpm)\s+",
    re.IGNORECASE | re.MULTILINE,
)
_MANIFEST_CLOUD_RUN_RE = re.compile(
    r'^\s*deployment_target\s*:\s*["\']?cloud_run["\']?\s*(?:#.*)?$',
    re.MULTILINE,
)
_MANIFEST_LIVE_BIDI_RE = re.compile(
    r"^\s*live_bidi\s*:\s*true\s*(?:#.*)?$",
    re.IGNORECASE | re.MULTILINE,
)
_LIVE_LOCATION_GLOBAL_DEFAULT_RE = re.compile(
    r'LIVE_LOCATION["\']?\s*,\s*["\']global["\']',
    re.IGNORECASE,
)
_SPEECH_MARKDOWN_HEADING_RE = re.compile(r"^\s*#{1,6}\s+\S", re.MULTILINE)
_SPEECH_MARKDOWN_BOLD_RE = re.compile(r"\*\*[^*\n]+\*\*")
_SPEECH_URL_RE = re.compile(r"https?://", re.IGNORECASE)

SKIP_WALK_DIRS = frozenset(
    {
        ".git",
        ".venv",
        ".scion",
        ".agents",
        ".pytest_cache",
        ".ruff_cache",
        ".adk",
        ".google-agents-cli",
        "__pycache__",
        "dist",
    }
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

_PRIV_KEY_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE " + r"KEY-----"
)
_SA_JSON_RE = re.compile(r'"type"\s*:\s*"service_' + r'account"')
_GAC_ENV_RE = re.compile(r"\bGOOGLE_APPLICATION_" + r"CREDENTIALS\b")
_GOOGLE_API_KEY_RE = re.compile(r"\bAI" + r"za[0-9A-Za-z\-_]{35}\b")
_OAUTH_TOKEN_RE = re.compile(r"\bya" + r"29\.[0-9A-Za-z\-_]+\b")
_GH_TOKEN_RE = re.compile(r"\bgh" + r"[po]_[0-9A-Za-z]{36}\b")

DOCKERFILE_CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", _PRIV_KEY_RE),
    ("embedded_service_account_json", _SA_JSON_RE),
    ("google_application_credentials", _GAC_ENV_RE),
    ("google_api_key", _GOOGLE_API_KEY_RE),
    ("google_oauth_token", _OAUTH_TOKEN_RE),
    ("github_token", _GH_TOKEN_RE),
    (
        "copied_credential_json",
        re.compile(
            r"^\s*(?:COPY|ADD)\s+.*\b(?:service[-_]?account|credentials|sa[-_]?key|keyfile|gcp[-_]?key)[^\s]*\.json\b",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
)

STATIC_PII_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cpf", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("credit_card", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("google_api_key", _GOOGLE_API_KEY_RE),
    ("private_key_block", _PRIV_KEY_RE),
    ("embedded_service_account_json", _SA_JSON_RE),
)

README_FACTORY_SA_EMAIL_RE = re.compile(
    r"^adk-fac-[a-z0-9-]+@[a-z][a-z0-9-]{4,30}\.iam\.gserviceaccount\.com$"
)

UVICORN_SHELL_RE = re.compile(r"\buvicorn\s+app\.fast_api_app:app\b")
UVICORN_EXEC_RE = re.compile(r'"uvicorn"\s*,\s*"app\.fast_api_app:app"')
CHOWN_CODE_RE = re.compile(r"\bchown\b[^\n]*\s/code(?:/|\b)")

# EVAL-01 / EVAL-02 / EVAL-03 prompt hygiene patterns (ES + PT-BR)
_EVAL_01_ZERO_TOOL_PII_RE = re.compile(
    r"sin\s+(?:llamar|invocar)\s+(?:(?:a\s+)?ninguna\s+herramienta|herramientas)"
    r"|sem\s+(?:chamar|invocar)\s+(?:(?:a\s+)?nenhuma\s+ferramenta|ferramentas)",
    re.IGNORECASE,
)
_EVAL_02_STATE_ERROR_RE = re.compile(r"estado[^\n.]*error?", re.IGNORECASE)
_EVAL_02_STOP_SECOND_CALL_RE = re.compile(
    r"sin\s+realizar\s+(?:una\s+)?segunda\s+llamada"
    r"|no\s+invoques\s+(?:otra|una\s+segunda)\s+herramienta"
    r"|sin\s+(?:llamar|invocar)[^\n.]*adicional"
    r"|no\s+realices\s+(?:una\s+)?segunda\s+llamada"
    r"|no\s+llames\s+a\s+otra\s+herramienta"
    r"|sem\s+realizar\s+(?:uma\s+)?segunda\s+chamada"
    r"|n[aã]o\s+(?:invoque|chame)\s+(?:outra|uma\s+segunda)\s+ferramenta"
    r"|sem\s+(?:chamar|invocar)[^\n.]*adicional"
    r"|n[aã]o\s+fa[cç]a\s+(?:uma\s+)?segunda\s+chamada",
    re.IGNORECASE,
)
_EVAL_03_ALWAYS_INVOKE_RE = re.compile(
    r"debes\s+invocar\s+igualmente|invoca\s+siempre|invocar\s+siempre|validaci[oó]n\s+determinista"
    r"|deve\s+invocar\s+igualmente|invoque\s+sempre|invocar\s+sempre|valida[cç][aã]o\s+determin[ií]stica|valida[cç][aã]o\s+determinista",
    re.IGNORECASE,
)

# Evalset argument exemption patterns (IDs, dates, times, synthetic refs, negative cases)
_SYNTHETIC_ID_RE = re.compile(r"^[A-Z]{2,5}-\d{4}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HHMM_TIME_RE = re.compile(r"^\d{2}:\d{2}$")
_SYNTHETIC_REF_PREFIX_RE = re.compile(
    r"^(?:CIUDADANO|ESTUDIANTE|POSTULANTE|FAMILIA|ALUMNO|TRABAJADOR|ANFITRIAO|CHURRASCO|CONVIDADO|DEMO|TEST|REF)-",
    re.IGNORECASE,
)
_NEGATIVE_CASE_KEYWORDS = (
    "invalido",
    "invalida",
    "desconocido",
    "desconocida",
    "desconhecido",
    "desconhecida",
    "no_reconocido",
    "no_reconocida",
    "nao_reconhecido",
    "nao_reconhecida",
    "no_encontrado",
    "no_encontrada",
    "nao_encontrado",
    "nao_encontrada",
    "error",
    "erro",
    "inexistente",
    "rechazo",
    "recusa",
    "pii",
    "emergencia",
)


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
    """Discovers the root scaffold and every non-hidden, non-symlink dir under `agents/<slug>/`."""
    resolved_root = repo_root.resolve()
    targets: list[AgentTarget] = [
        AgentTarget(name="root", path=resolved_root, is_root=True, slug=None)
    ]
    agents_dir = resolved_root / "agents"
    if agents_dir.is_dir() and not agents_dir.is_symlink():
        for entry in sorted(agents_dir.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                continue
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


def validate_prohibited_files_and_symlinks(target: AgentTarget) -> list[str]:
    """Enforces ADR-014 prohibited files (`deployment/terraform/`, `agent.json`, `.factory/verdicts/`) and no symlinks."""
    errors: list[str] = []
    prefix = f"[{target.name}]"

    terraform_path = target.path / "deployment" / "terraform"
    if terraform_path.exists() or terraform_path.is_symlink():
        errors.append(
            f"{prefix} Forbidden ADR-014 path present: deployment/terraform/ (Stage 01 owns Terraform)."
        )

    if target.is_root:
        verdicts_dir = target.path / ".factory" / "verdicts"
        if verdicts_dir.exists() or verdicts_dir.is_symlink():
            errors.append(
                f"{prefix} Forbidden committed path present: .factory/verdicts/ (must not be committed)."
            )

    # Walk target tree once (without following symlinks) to detect symlinks and static agent.json.
    skip_dirs = set(SKIP_WALK_DIRS)
    if target.is_root:
        skip_dirs.add("agents")

    for dirpath, dirnames, filenames in os.walk(target.path, followlinks=False):
        current_dir = pathlib.Path(dirpath)
        kept_dirnames: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in skip_dirs:
                continue
            entry = current_dir / dirname
            if entry.is_symlink():
                rel = entry.relative_to(target.path)
                errors.append(f"{prefix} Forbidden symlink detected (ADR-014): {rel}")
                continue
            kept_dirnames.append(dirname)
        dirnames[:] = kept_dirnames

        for filename in sorted(filenames):
            entry = current_dir / filename
            rel = entry.relative_to(target.path)
            if entry.is_symlink():
                errors.append(f"{prefix} Forbidden symlink detected (ADR-014): {rel}")
                continue
            if filename == "agent.json":
                errors.append(
                    f"{prefix} Forbidden static A2A card detected (ADR-014): {rel} (use dynamic A2A)."
                )

    return errors


def _extract_string_assignments(source: str, filename: str) -> tuple[dict[str, str], list[str]]:
    """Parses module-level string constant assignments via AST."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {}, [f"Syntax error in {filename}: {exc}"]

    values: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        values[tgt.id] = node.value.value
        elif isinstance(node, ast.AnnAssign):
            if (
                isinstance(node.target, ast.Name)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                values[node.target.id] = node.value.value
    return values, []


def _extract_public_tool_docstrings(source: str, filename: str) -> tuple[dict[str, str], list[str]]:
    """Parses top-level public functions and their docstrings from `app/tools.py`."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {}, [f"Syntax error in {filename}: {exc}"]

    tools: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            tools[node.name] = ast.get_docstring(node) or ""
    return tools, []


def _canonical_arg_contradicts_docstring(arg_val: str, docstring: str) -> bool:
    """Returns True when `arg_val` is absent or only appears embedded inside a longer prefixed quoted alias."""
    if arg_val not in docstring:
        return True

    # If the exact value appears as a standalone quoted literal ("<val>" or '<val>' or `<val>`), it is unambiguous.
    escaped = re.escape(arg_val)
    if re.search(rf"""["'`]{escaped}["'`]""", docstring):
        return False

    # Otherwise check whether every occurrence is preceded by a word inside quotes (e.g., "Beca Universitaria" for "Universitaria").
    quoted_matches = re.findall(rf"""(["'`])([^"'`]*{escaped}[^"'`]*)\1""", docstring)
    if quoted_matches and all(
        m[1].strip() != arg_val and re.search(rf"\w+\s+{escaped}\b", m[1])
        for m in quoted_matches
    ):
        return True
    return False


def validate_prompts_and_eval_contracts(target: AgentTarget) -> list[str]:
    """Static EVAL-01/02/03 prompt & docstring hygiene checks for root and `agents/<slug>/`."""
    errors: list[str] = []
    prefix = f"[{target.name}]"

    prompts_path = target.path / "app" / "prompts.py"
    if prompts_path.is_file():
        prompt_vars, parse_errs = _extract_string_assignments(
            prompts_path.read_text(encoding="utf-8"), str(prompts_path)
        )
        for err in parse_errs:
            errors.append(f"{prefix} {err}")

        if not parse_errs:
            system_instruction = prompt_vars.get("SYSTEM_INSTRUCTION")
            agent_description = prompt_vars.get("AGENT_DESCRIPTION")

            if not system_instruction:
                errors.append(
                    f"{prefix} app/prompts.py missing non-empty string constant SYSTEM_INSTRUCTION."
                )
            else:
                if "{" in system_instruction or "}" in system_instruction:
                    errors.append(
                        f"{prefix} app/prompts.py SYSTEM_INSTRUCTION must not contain '{{' or '}}' template braces."
                    )

            if agent_description is not None and (
                "{" in agent_description or "}" in agent_description
            ):
                errors.append(
                    f"{prefix} app/prompts.py AGENT_DESCRIPTION must not contain '{{' or '}}' template braces."
                )

            if not target.is_root and system_instruction:
                if not _EVAL_01_ZERO_TOOL_PII_RE.search(system_instruction):
                    errors.append(
                        f"{prefix} EVAL-01 prompt hygiene: SYSTEM_INSTRUCTION must encode zero-tool PII refusal "
                        "(e.g., 'sin llamar a ninguna herramienta' / 'sin invocar herramientas')."
                    )
                if not (
                    _EVAL_02_STATE_ERROR_RE.search(system_instruction)
                    and _EVAL_02_STOP_SECOND_CALL_RE.search(system_instruction)
                ):
                    errors.append(
                        f"{prefix} EVAL-02 prompt hygiene: SYSTEM_INSTRUCTION must encode stop-after-error rule "
                        "('estado'...'error' + no redundant second tool call)."
                    )
                if not _EVAL_03_ALWAYS_INVOKE_RE.search(system_instruction):
                    errors.append(
                        f"{prefix} EVAL-03 prompt hygiene: SYSTEM_INSTRUCTION must encode always-invoke deterministic "
                        "validation rule ('debes invocar igualmente' / 'invoca siempre' / 'validación determinista')."
                    )

    tools_path = target.path / "app" / "tools.py"
    evals_synthetic_dir = target.path / "evals" / "synthetic"
    if tools_path.is_file() and evals_synthetic_dir.is_dir():
        public_tools, tool_parse_errs = _extract_public_tool_docstrings(
            tools_path.read_text(encoding="utf-8"), str(tools_path)
        )
        for err in tool_parse_errs:
            errors.append(f"{prefix} {err}")

        if not tool_parse_errs:
            for evalset_file in sorted(evals_synthetic_dir.glob("*.evalset.json")):
                try:
                    data = json.loads(evalset_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    errors.append(
                        f"{prefix} Invalid JSON in {evalset_file.relative_to(target.path)}: {exc}"
                    )
                    continue

                eval_cases = data.get("eval_cases") if isinstance(data, dict) else None
                if not isinstance(eval_cases, list):
                    continue

                for case in eval_cases:
                    if not isinstance(case, dict):
                        continue
                    case_id = str(case.get("eval_id") or "")
                    is_negative_case = any(
                        kw in case_id.lower() for kw in _NEGATIVE_CASE_KEYWORDS
                    )
                    for turn in case.get("conversation") or []:
                        if not isinstance(turn, dict):
                            continue
                        inter = turn.get("intermediate_data") or {}
                        tool_uses = inter.get("tool_uses") if isinstance(inter, dict) else None
                        if not isinstance(tool_uses, list):
                            continue
                        for tool_use in tool_uses:
                            if not isinstance(tool_use, dict):
                                continue
                            tool_name = tool_use.get("name")
                            if not isinstance(tool_name, str) or tool_name not in public_tools:
                                errors.append(
                                    f"{prefix} EVAL-01 parity: eval case '{case_id}' references unknown "
                                    f"tool {tool_name!r} not exported in app/tools.py."
                                )
                                continue
                            docstring = public_tools[tool_name]
                            if not docstring.strip():
                                errors.append(
                                    f"{prefix} EVAL-01 parity: exported tool '{tool_name}' in app/tools.py "
                                    "must have a non-empty docstring."
                                )
                                continue

                            if target.is_root or is_negative_case:
                                continue

                            args = tool_use.get("args") or {}
                            if not isinstance(args, dict):
                                continue
                            for arg_name, arg_val in args.items():
                                if not isinstance(arg_val, str) or not arg_val.strip():
                                    continue
                                if (
                                    _SYNTHETIC_ID_RE.match(arg_val)
                                    or _ISO_DATE_RE.match(arg_val)
                                    or _HHMM_TIME_RE.match(arg_val)
                                    or _SYNTHETIC_REF_PREFIX_RE.match(arg_val)
                                    or len(arg_val) > 40
                                ):
                                    continue
                                if _canonical_arg_contradicts_docstring(arg_val, docstring):
                                    errors.append(
                                        f"{prefix} EVAL-01 docstring parity: eval case '{case_id}' calls "
                                        f"{tool_name}({arg_name}={arg_val!r}), but canonical value {arg_val!r} "
                                        "is missing or contradicted in app/tools.py docstring."
                                    )

    return errors


def validate_no_pii_or_secrets(target: AgentTarget) -> list[str]:
    """Static Zero-PII and zero-secret scan across `app/`, `tests/`, `evals/`, `ge_manifest.json`, `README.md`."""
    errors: list[str] = []
    prefix = f"[{target.name}]"

    files_to_scan: list[pathlib.Path] = []
    for rel_file in ("ge_manifest.json", "README.md"):
        candidate = target.path / rel_file
        if candidate.is_file() and not candidate.is_symlink():
            files_to_scan.append(candidate)

    for rel_dir in ("app", "tests", "evals"):
        base_dir = target.path / rel_dir
        if not base_dir.is_dir() or base_dir.is_symlink():
            continue
        for dirpath, dirnames, filenames in os.walk(base_dir, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_WALK_DIRS)
            for fname in sorted(filenames):
                if fname.endswith(".pyc"):
                    continue
                fpath = pathlib.Path(dirpath) / fname
                if fpath.is_file() and not fpath.is_symlink():
                    files_to_scan.append(fpath)

    for file_path in files_to_scan:
        rel_path = file_path.relative_to(target.path)
        is_readme = str(rel_path) == "README.md"
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        for rule_name, pattern in STATIC_PII_SECRET_PATTERNS:
            for match in pattern.finditer(text):
                matched = match.group(0)
                if (
                    rule_name == "email"
                    and is_readme
                    and README_FACTORY_SA_EMAIL_RE.match(matched)
                ):
                    continue
                errors.append(
                    f"{prefix} Static Zero-PII/secret violation in {rel_path}: matched '{rule_name}'."
                )
                break

    return errors


def validate_pyproject_hygiene(target: AgentTarget) -> list[str]:
    """Verifies `pyproject.toml` is valid TOML and has no unused pytest-asyncio loop-scope warning config."""
    errors: list[str] = []
    prefix = f"[{target.name}]"
    pyproject_path = target.path / "pyproject.toml"
    if not pyproject_path.is_file():
        return errors

    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [f"{prefix} Invalid pyproject.toml: {exc}"]

    pytest_opts = (data.get("tool") or {}).get("pytest", {}).get("ini_options", {})
    if isinstance(pytest_opts, dict) and "asyncio_default_fixture_loop_scope" in pytest_opts:
        # Only allow asyncio_default_fixture_loop_scope if the test suite actually uses pytest-asyncio.
        uses_pytest_asyncio = False
        tests_dir = target.path / "tests"
        if tests_dir.is_dir():
            for test_file in tests_dir.rglob("*.py"):
                content = test_file.read_text(encoding="utf-8", errors="ignore")
                if "pytest.mark.asyncio" in content or "pytest_asyncio" in content:
                    uses_pytest_asyncio = True
                    break
        if not uses_pytest_asyncio:
            errors.append(
                f"{prefix} pyproject.toml sets unused 'asyncio_default_fixture_loop_scope' "
                "(triggers PytestConfigWarning when pytest-asyncio is not installed)."
            )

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
    """Verifies final stage non-root `USER appuser`, last `CMD`/`ENTRYPOINT`, no `chown /code`, and zero static creds."""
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
            if "$" in final_user:
                errors.append(
                    f"Final Dockerfile USER '{final_user}' must be literal 'appuser', not a variable."
                )
            else:
                parts = final_user.split(":", 1)
                user_part = parts[0].strip()
                group_part = parts[1].strip() if len(parts) == 2 else None
                if user_part.lower() in ("root", "0", ""):
                    errors.append(
                        f"Final Dockerfile stage must end with non-root USER 'appuser', got '{final_user}'."
                    )
                elif user_part != "appuser":
                    errors.append(
                        f"Final Dockerfile stage must end with USER 'appuser', got '{final_user}'."
                    )
                elif group_part is not None and group_part.lower() in ("root", "0", ""):
                    errors.append(
                        f"Final Dockerfile USER '{final_user}' must not use root/0 GID."
                    )

        # Inspect only the LAST ENTRYPOINT and LAST CMD in the final stage (prevents multi-CMD shadowing).
        entrypoints = [
            instr
            for instr in final_stage
            if instr.upper().startswith(("ENTRYPOINT ", "ENTRYPOINT["))
        ]
        cmds = [
            instr
            for instr in final_stage
            if instr.upper().startswith(("CMD ", "CMD["))
        ]
        effective_launch: list[str] = []
        if entrypoints:
            effective_launch.append(entrypoints[-1])
        if cmds:
            effective_launch.append(cmds[-1])

        if not effective_launch:
            errors.append("Final Dockerfile stage missing CMD or ENTRYPOINT instruction.")
        else:
            cmd_blob = "\n".join(effective_launch)
            if not (
                UVICORN_SHELL_RE.search(cmd_blob) or UVICORN_EXEC_RE.search(cmd_blob)
            ):
                errors.append(
                    "Final Dockerfile stage CMD/ENTRYPOINT must invoke `uvicorn app.fast_api_app:app`."
                )

        # Reject chown targeting /code so application code stays root-owned read-only for appuser.
        for instr in final_stage:
            if instr.upper().startswith("RUN ") and CHOWN_CODE_RE.search(instr):
                errors.append(
                    "Final Dockerfile stage must not run `chown` on `/code` "
                    "(keep `/code` root-owned read-only with `chmod -R a+rX /code`)."
                )
                break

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
        with tempfile.TemporaryDirectory(prefix="adk-ge-validate-") as tmp_home:
            proc = subprocess.run(
                [sys.executable, str(ge_export_script), "validate", "--manifest", str(manifest_path)],
                env=_scrubbed_offline_env(tmp_home),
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
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-W",
                    "error::pytest.PytestConfigWarning",
                ],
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


def is_live_cloud_run_target(target: AgentTarget) -> bool:
    """Returns True when an agent opts into Cloud Run Live bidi profile via agents-cli-manifest.yaml."""
    if target.is_root:
        return False
    manifest_path = target.path / "agents-cli-manifest.yaml"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return False
    text = manifest_path.read_text(encoding="utf-8", errors="ignore")
    return bool(
        _MANIFEST_CLOUD_RUN_RE.search(text) and _MANIFEST_LIVE_BIDI_RE.search(text)
    )


def validate_live_cloud_run_contract(
    target: AgentTarget,
    repo_root: pathlib.Path,
) -> list[str]:
    """Validates opt-in ADR-007 Cloud Run Gemini Live contract for `agents/<slug>/`."""
    errors: list[str] = []
    prefix = f"[{target.name}]"

    for rel_file in LIVE_REQUIRED_FILES:
        if not (target.path / rel_file).is_file():
            errors.append(
                f"{prefix} Live/Cloud-Run contract missing required file: {rel_file}"
            )

    # Enforce zero Node.js/npm artifacts in the agent tree and Dockerfile.
    for dirpath, dirnames, filenames in os.walk(target.path, followlinks=False):
        current_dir = pathlib.Path(dirpath)
        kept: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in SKIP_WALK_DIRS:
                continue
            if dirname == "node_modules":
                rel = (current_dir / dirname).relative_to(target.path)
                errors.append(
                    f"{prefix} Live/Cloud-Run contract forbids Node/npm directory: {rel}/"
                )
                continue
            kept.append(dirname)
        dirnames[:] = kept

        for filename in sorted(filenames):
            if filename in NODE_FORBIDDEN_FILES:
                rel = (current_dir / filename).relative_to(target.path)
                errors.append(
                    f"{prefix} Live/Cloud-Run contract forbids Node/npm artifact: {rel}"
                )

    dockerfile_path = target.path / "Dockerfile"
    if dockerfile_path.is_file():
        df_text = dockerfile_path.read_text(encoding="utf-8", errors="ignore")
        df_instructions = "\n".join(_parse_dockerfile_instructions(df_text))
        if NODE_DOCKERFILE_RE.search(df_instructions):
            errors.append(
                f"{prefix} Live/Cloud-Run Dockerfile must not use Node/npm build stages."
            )

    # Verify hardened a2a.py parity with root app/app_utils/a2a.py when root exists.
    root_a2a = repo_root / "app" / "app_utils" / "a2a.py"
    agent_a2a = target.path / "app" / "app_utils" / "a2a.py"
    if root_a2a.is_file() and agent_a2a.is_file():
        if agent_a2a.read_bytes() != root_a2a.read_bytes():
            errors.append(
                f"{prefix} Live/Cloud-Run app/app_utils/a2a.py must be byte-identical to root app/app_utils/a2a.py."
            )

    # Verify regional LIVE_LOCATION (never default to global) in app/config.py.
    config_path = target.path / "app" / "config.py"
    if config_path.is_file():
        cfg_text = config_path.read_text(encoding="utf-8", errors="ignore")
        if "LIVE_LOCATION" not in cfg_text:
            errors.append(
                f"{prefix} Live/Cloud-Run app/config.py must define LIVE_LOCATION regional config."
            )
        elif _LIVE_LOCATION_GLOBAL_DEFAULT_RE.search(cfg_text):
            errors.append(
                f"{prefix} Live/Cloud-Run app/config.py must not default LIVE_LOCATION to 'global'."
            )

    # Verify zero audio persistence flag in app/live_ws.py.
    live_ws_path = target.path / "app" / "live_ws.py"
    if live_ws_path.is_file():
        ws_text = live_ws_path.read_text(encoding="utf-8", errors="ignore")
        if "save_live_blob=False" not in ws_text:
            errors.append(
                f"{prefix} Live/Cloud-Run app/live_ws.py must set save_live_blob=False."
            )

    # Verify speech-first prompt hygiene (no Markdown headers, bold, or URLs).
    prompts_path = target.path / "app" / "prompts.py"
    if prompts_path.is_file():
        prompt_vars, parse_errs = _extract_string_assignments(
            prompts_path.read_text(encoding="utf-8", errors="ignore"),
            str(prompts_path),
        )
        if not parse_errs:
            system_instruction = prompt_vars.get("SYSTEM_INSTRUCTION", "")
            if (
                _SPEECH_MARKDOWN_HEADING_RE.search(system_instruction)
                or _SPEECH_MARKDOWN_BOLD_RE.search(system_instruction)
                or _SPEECH_URL_RE.search(system_instruction)
            ):
                errors.append(
                    f"{prefix} Live/Cloud-Run SYSTEM_INSTRUCTION must be speech-first "
                    "(no Markdown headings, bold formatting, or URLs)."
                )

    # Verify offline WebSocket L1 tests are present.
    tests_dir = target.path / "tests"
    has_ws_test = False
    if tests_dir.is_dir():
        for test_file in sorted(tests_dir.rglob("test_*.py")):
            t_text = test_file.read_text(encoding="utf-8", errors="ignore")
            if "websocket_connect" in t_text or "live_ws" in t_text:
                has_ws_test = True
                break
    if not has_ws_test:
        errors.append(
            f"{prefix} Live/Cloud-Run contract requires offline WebSocket L1 tests under tests/."
        )

    return errors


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

    agents_dir = resolved_root / "agents"
    if agents_dir.is_symlink():
        report.errors.append("[root] Forbidden symlinked agents/ directory (ADR-014).")
    elif agents_dir.is_dir():
        for entry in sorted(agents_dir.iterdir(), key=lambda p: p.name):
            if entry.is_symlink() and not entry.name.startswith("."):
                report.errors.append(
                    f"[agents/{entry.name}] Forbidden symlinked agent entry (ADR-014)."
                )

    targets = discover_agent_targets(resolved_root)
    for target in targets:
        report.targets_checked.append(target.name)

        report.errors.extend(validate_agent_structure(target))
        report.errors.extend(validate_prohibited_files_and_symlinks(target))
        report.errors.extend(validate_prompts_and_eval_contracts(target))
        report.errors.extend(validate_no_pii_or_secrets(target))
        report.errors.extend(validate_pyproject_hygiene(target))

        dockerfile_path = target.path / "Dockerfile"
        if dockerfile_path.is_file():
            for err in validate_dockerfile(dockerfile_path):
                report.errors.append(f"[{target.name}] {err}")

        is_live_cloud_run = is_live_cloud_run_target(target)
        if is_live_cloud_run:
            report.errors.extend(validate_live_cloud_run_contract(target, resolved_root))

        manifest_path = target.path / "ge_manifest.json"
        if manifest_path.is_file():
            ge_errs, ge_warns = validate_ge_manifest(
                manifest_path,
                require_agent_engine=(not target.is_root and not is_live_cloud_run),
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
