#!/usr/bin/env python3
"""Helper to build or apply Vertex AI Agent Engine `APP_URL` metadata patches (KZ-2026-11-27-03).

Eliminates NIT-01 (`http://0.0.0.0:8000/a2a/app` on fresh deploys) by setting `APP_URL`
in `spec.deploymentSpec.env` without ever injecting reserved GCP project environment
variables (`GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_QUOTA_PROJECT`) that cause HTTP 400
`FAILED_PRECONDITION` errors on Vertex AI Agent Engine.

Defaults to `--dry-run` (offline-safe, zero network calls). Pass `--apply` only from an
authorized deployer context with valid ADC/gcloud credentials.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

RESERVED_AGENT_ENGINE_ENV_VARS: frozenset[str] = frozenset(
    {
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_QUOTA_PROJECT",
    }
)

REASONING_ENGINE_RESOURCE_RE = re.compile(
    r"^projects/(?P<project>[a-z0-9-]+)/locations/(?P<location>[a-z0-9-]+)/reasoningEngines/(?P<engine_id>[A-Za-z0-9-]+)$"
)
VALID_API_VERSIONS: tuple[str, ...] = ("v1", "v1beta1")


def sanitize_app_url(raw_url: str) -> str:
    """Validates and normalizes APP_URL (stdlib-only mirror of app.app_utils.a2a.sanitize_app_url)."""
    if not isinstance(raw_url, str):
        raise ValueError("APP_URL must be a valid HTTP or HTTPS URL string.")
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("APP_URL cannot be empty.")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        raise ValueError("APP_URL contains disallowed control characters.")
    if any(ch.isspace() for ch in cleaned) or "\\" in cleaned:
        raise ValueError("APP_URL must not contain internal whitespace or backslashes.")
    if "?" in cleaned or "#" in cleaned:
        raise ValueError("APP_URL must not include query parameters or fragments.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            f"APP_URL must use http or https scheme, got: {parsed.scheme!r}."
        )
    if not parsed.hostname:
        raise ValueError("APP_URL must include a valid hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("APP_URL must not contain embedded credentials.")
    if parsed.params or parsed.query or parsed.fragment:
        raise ValueError("APP_URL must not include params, query, or fragments.")

    # Triggers ValueError if an out-of-range or non-numeric port was provided.
    _ = parsed.port

    clean_path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{clean_path}"


def parse_reasoning_engine_resource(resource_name: str) -> tuple[str, str, str]:
    """Parses and validates a Vertex AI ReasoningEngine resource name."""
    if not isinstance(resource_name, str):
        raise ValueError("resource_name must be a string.")
    cleaned = resource_name.strip()
    match = REASONING_ENGINE_RESOURCE_RE.match(cleaned)
    if not match:
        raise ValueError(
            "Invalid ReasoningEngine resource name. Expected "
            "'projects/<project>/locations/<location>/reasoningEngines/<id>', "
            f"got {resource_name!r}."
        )
    return match.group("project"), match.group("location"), match.group("engine_id")


def derive_agent_engine_app_url(resource_name: str) -> str:
    """Derives the canonical Vertex AI Agent Engine HTTPS base URL for a resource name."""
    project, location, engine_id = parse_reasoning_engine_resource(resource_name)
    raw = (
        f"https://{location}-aiplatform.googleapis.com/reasoningEngines/v1/"
        f"projects/{project}/locations/{location}/reasoningEngines/{engine_id}/api"
    )
    return sanitize_app_url(raw)


def merge_deployment_env(
    existing_env: list[dict[str, Any]] | None,
    *,
    app_url: str,
) -> tuple[list[dict[str, str]], list[str]]:
    """Merges APP_URL into `deploymentSpec.env` while stripping reserved project env vars."""
    sanitized_url = sanitize_app_url(app_url)
    merged: list[dict[str, str]] = []
    stripped_reserved: list[str] = []
    seen_names: set[str] = set()

    for entry in existing_env or []:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        value = entry.get("value")
        if not isinstance(name, str) or not name.strip():
            continue
        clean_name = name.strip()
        if clean_name in RESERVED_AGENT_ENGINE_ENV_VARS:
            stripped_reserved.append(clean_name)
            continue
        if clean_name == "APP_URL" or clean_name in seen_names:
            continue
        if isinstance(value, str):
            merged.append({"name": clean_name, "value": value})
            seen_names.add(clean_name)

    merged.append({"name": "APP_URL", "value": sanitized_url})
    return merged, stripped_reserved


def build_patch_request(
    resource_name: str,
    *,
    existing_env: list[dict[str, Any]] | None = None,
    app_url: str | None = None,
    api_version: str = "v1beta1",
) -> dict[str, Any]:
    """Builds the exact Vertex AI Agent Engine PATCH request metadata and JSON payload."""
    if api_version not in VALID_API_VERSIONS:
        raise ValueError(
            f"Unsupported api_version {api_version!r}; expected one of {VALID_API_VERSIONS}."
        )
    project, location, engine_id = parse_reasoning_engine_resource(resource_name)
    canonical_resource = (
        f"projects/{project}/locations/{location}/reasoningEngines/{engine_id}"
    )
    target_app_url = (
        sanitize_app_url(app_url)
        if app_url is not None
        else derive_agent_engine_app_url(canonical_resource)
    )
    merged_env, stripped_reserved = merge_deployment_env(
        existing_env, app_url=target_app_url
    )

    # Hard safety invariant: reserved project env vars must never appear in deploymentSpec.env.
    env_names = {item["name"] for item in merged_env}
    leaked_reserved = env_names & RESERVED_AGENT_ENGINE_ENV_VARS
    if leaked_reserved:  # pragma: no cover - defensive invariant
        raise RuntimeError(f"Reserved env vars leaked into patch payload: {sorted(leaked_reserved)}")

    update_mask = "spec.deploymentSpec.env"
    endpoint = (
        f"https://{location}-aiplatform.googleapis.com/{api_version}/"
        f"{canonical_resource}?updateMask={update_mask}"
    )
    return {
        "method": "PATCH",
        "url": endpoint,
        "resource_name": canonical_resource,
        "app_url": target_app_url,
        "update_mask": update_mask,
        "stripped_reserved_env_vars": stripped_reserved,
        "body": {
            "spec": {
                "deploymentSpec": {
                    "env": merged_env,
                }
            }
        },
    }


def _obtain_access_token(token_env_var: str | None = None) -> str:
    """Obtains a short-lived GCP OAuth2 access token from env var or gcloud CLI."""
    if token_env_var:
        token = os.environ.get(token_env_var, "").strip()
        if not token:
            raise RuntimeError(f"Environment variable '{token_env_var}' is empty or unset.")
        return token
    proc = subprocess.run(
        ["gcloud", "auth", "print-access-token"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        raise RuntimeError(f"Failed to obtain GCP access token via gcloud: {detail}")
    return proc.stdout.strip()


def _http_json_request(
    method: str,
    url: str,
    *,
    access_token: str,
    quota_project: str | None = None,
    body: dict[str, Any] | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Executes an HTTPS JSON request against the Vertex AI REST API."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS endpoint: {url!r}")
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }
    if quota_project:
        headers["x-goog-user-project"] = quota_project
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        raw = resp.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def fetch_existing_env(
    resource_name: str,
    *,
    access_token: str,
    api_version: str = "v1beta1",
    quota_project: str | None = None,
) -> list[dict[str, Any]]:
    """Reads the current `spec.deploymentSpec.env` list from a live ReasoningEngine."""
    project, location, engine_id = parse_reasoning_engine_resource(resource_name)
    get_url = (
        f"https://{location}-aiplatform.googleapis.com/{api_version}/"
        f"projects/{project}/locations/{location}/reasoningEngines/{engine_id}"
    )
    payload = _http_json_request(
        "GET", get_url, access_token=access_token, quota_project=quota_project
    )
    spec = payload.get("spec") if isinstance(payload, dict) else None
    dep_spec = spec.get("deploymentSpec") if isinstance(spec, dict) else None
    env = dep_spec.get("env") if isinstance(dep_spec, dict) else None
    return env if isinstance(env, list) else []


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parses CLI flags for the Vertex AI Agent Engine APP_URL patch helper."""
    parser = argparse.ArgumentParser(
        description=(
            "Build (dry-run by default) or apply Vertex AI Agent Engine APP_URL "
            "patches without injecting reserved GCP project env vars."
        )
    )
    parser.add_argument(
        "--resource",
        action="append",
        required=True,
        dest="resources",
        help=(
            "Vertex AI ReasoningEngine resource name "
            "(projects/<project>/locations/<location>/reasoningEngines/<id>). Repeatable."
        ),
    )
    parser.add_argument(
        "--app-url",
        default=None,
        help="Optional explicit APP_URL override (only valid with a single --resource).",
    )
    parser.add_argument(
        "--existing-env-json",
        default=None,
        help="Optional JSON array of existing {name, value} env entries for offline dry-run.",
    )
    parser.add_argument(
        "--api-version",
        choices=VALID_API_VERSIONS,
        default="v1beta1",
        help="Vertex AI REST API version (default: v1beta1).",
    )
    parser.add_argument(
        "--quota-project",
        default=None,
        help="Optional x-goog-user-project header value when applying live patches.",
    )
    parser.add_argument(
        "--access-token-env",
        default=None,
        help="Optional env var holding an OAuth2 access token when using --apply.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Print the sanitized PATCH request(s) as JSON without calling GCP (default).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help="Fetch current deploymentSpec.env and send live Vertex AI PATCH request(s).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning 0 on success and 1 on validation or API error."""
    args = parse_args(argv)
    if args.app_url is not None and len(args.resources) > 1:
        print(
            "ERROR: --app-url override can only be used with a single --resource.",
            file=sys.stderr,
        )
        return 1

    existing_env_override: list[dict[str, Any]] | None = None
    if args.existing_env_json is not None:
        try:
            parsed_env = json.loads(args.existing_env_json)
        except json.JSONDecodeError as exc:
            print(f"ERROR: Invalid --existing-env-json: {exc}", file=sys.stderr)
            return 1
        if not isinstance(parsed_env, list):
            print("ERROR: --existing-env-json must be a JSON array.", file=sys.stderr)
            return 1
        existing_env_override = parsed_env

    results: list[dict[str, Any]] = []
    access_token: str | None = None
    if args.apply:
        try:
            access_token = _obtain_access_token(args.access_token_env)
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    for resource in args.resources:
        try:
            current_env = existing_env_override
            if args.apply and current_env is None and access_token is not None:
                current_env = fetch_existing_env(
                    resource,
                    access_token=access_token,
                    api_version=args.api_version,
                    quota_project=args.quota_project,
                )
            patch_req = build_patch_request(
                resource,
                existing_env=current_env,
                app_url=args.app_url,
                api_version=args.api_version,
            )
            if args.apply and access_token is not None:
                response = _http_json_request(
                    patch_req["method"],
                    patch_req["url"],
                    access_token=access_token,
                    quota_project=args.quota_project,
                    body=patch_req["body"],
                )
                results.append(
                    {
                        "dry_run": False,
                        "request": patch_req,
                        "response": response,
                    }
                )
            else:
                results.append({"dry_run": True, "request": patch_req})
        except (ValueError, urllib.error.URLError, RuntimeError) as exc:
            print(f"ERROR [{resource}]: {exc}", file=sys.stderr)
            return 1

    print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
