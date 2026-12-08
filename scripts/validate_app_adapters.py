#!/usr/bin/env python3
"""Validate NidoOS App Integration Contract (v1) host descriptor, env parity, and app adapter manifests."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

VALID_DISTRIBUTIONS = frozenset({"upstream-release", "vendor-deb-transitional", "os-native"})
VALID_CHANNELS = frozenset({"cli-json", "mcp-stdio", "mcp-unix", "uri-scheme", "dbus-sni", "ibus-bridge"})
VALID_HOST_CAPABILITIES = frozenset(
    {
        "ai-gateway",
        "updates",
        "crash-hook",
        "tray-handoff",
        "locale-sync",
        "uri-handler",
        "browser-policy",
        "ime-sync",
    }
)
EXPECTED_APPS = frozenset({"nidobox", "office", "nidocut", "agent", "email", "browser", "system"})

ENV_NAME_RE = re.compile(r"\b(NIDO_HOST_[A-Z0-9_]+)\b")


VALID_PLATFORMS = frozenset({"linux", "darwin", "win32", "ios", "android"})
VALID_EDITIONS = frozenset({"nidoos-distro", "nido-suite-standalone", "nido-mobile-client"})
VALID_TRANSPORTS = frozenset(
    {"http-loopback", "uds", "cli-json", "mcp-unix", "mcp-stdio", "uri-scheme", "https-remote"}
)


def validate_host_descriptor(path: Path) -> dict:
    if not path.is_file():
        raise AssertionError(f"Missing host descriptor: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("contractVersion") != 1:
        raise AssertionError(f"{path}: contractVersion must be 1, got {data.get('contractVersion')!r}")
    for key in ("hostName", "hostUiName", "bridgeBin"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise AssertionError(f"{path}: missing non-empty string '{key}'")
    if "platform" in data and data["platform"] not in VALID_PLATFORMS:
        raise AssertionError(f"{path}: invalid platform {data['platform']!r}")
    if "edition" in data and data["edition"] not in VALID_EDITIONS:
        raise AssertionError(f"{path}: invalid edition {data['edition']!r}")
    if "transports" in data:
        tr = data["transports"]
        if not isinstance(tr, list) or not tr or any(x not in VALID_TRANSPORTS for x in tr):
            raise AssertionError(f"{path}: invalid transports {tr!r}")
    ai = data.get("ai")
    if (
        not isinstance(ai, dict)
        or not isinstance(ai.get("stateCommand"), list)
        or not isinstance(ai.get("setCommand"), list)
        or not isinstance(ai.get("wakeCommand"), list)
        or not isinstance(ai.get("settingsCommand"), list)
    ):
        raise AssertionError(
            f"{path}: ai.stateCommand, ai.setCommand, ai.wakeCommand, and ai.settingsCommand must be JSON arrays"
        )
    upd = data.get("updates")
    if not isinstance(upd, dict) or not isinstance(upd.get("openCommand"), list):
        raise AssertionError(f"{path}: updates.openCommand must be a JSON array")
    tel = data.get("telemetry")
    if not isinstance(tel, dict) or not isinstance(tel.get("crashHookCommand"), list):
        raise AssertionError(f"{path}: telemetry.crashHookCommand must be a JSON array")
    apps = data.get("apps")
    if isinstance(apps, dict) and isinstance(apps.get("nidobox"), dict):
        nb = apps["nidobox"]
        if not isinstance(nb.get("statusCommand"), list) or not isinstance(nb.get("actionCommand"), list):
            raise AssertionError(f"{path}: apps.nidobox statusCommand and actionCommand must be JSON arrays")
    return data


def validate_contract_schemas(repo_root: Path) -> None:
    schemas_dir = repo_root / "docs" / "schemas"
    for fname in (
        "ai-policy-decision-v1.schema.json",
        "host-contract-v1.schema.json",
        "app-manifest-v1.schema.json",
    ):
        sp = schemas_dir / fname
        if not sp.is_file():
            raise AssertionError(f"Missing contract schema: {sp}")
        parsed = json.loads(sp.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict) or "properties" not in parsed or "required" not in parsed:
            raise AssertionError(f"Invalid JSON Schema object: {sp}")


def validate_adapter_block(manifest: dict, source_label: str, *, package_file_roots: list[Path] | None = None) -> None:
    adapter = manifest.get("adapter")
    if not isinstance(adapter, dict):
        raise AssertionError(f"{source_label}: missing 'adapter' declaration block")
    if adapter.get("contractVersion") != 1:
        raise AssertionError(f"{source_label}: adapter.contractVersion must be 1, got {adapter.get('contractVersion')!r}")
    dist = adapter.get("distribution")
    if dist not in VALID_DISTRIBUTIONS:
        raise AssertionError(f"{source_label}: invalid adapter.distribution {dist!r}")

    channels = adapter.get("channels")
    if not isinstance(channels, list) or not channels or any(ch not in VALID_CHANNELS for ch in channels):
        raise AssertionError(f"{source_label}: invalid adapter.channels {channels!r}")

    caps = adapter.get("hostCapabilities")
    if not isinstance(caps, list) or any(cap not in VALID_HOST_CAPABILITIES for cap in caps):
        raise AssertionError(f"{source_label}: invalid adapter.hostCapabilities {caps!r}")

    bridges = adapter.get("osBridges")
    if not isinstance(bridges, list):
        raise AssertionError(f"{source_label}: adapter.osBridges must be a list")
    for b in bridges:
        if not isinstance(b, str) or not b.startswith("/"):
            raise AssertionError(f"{source_label}: osBridge must be an absolute path, got {b!r}")
        if package_file_roots is not None and not b.startswith("/usr/libexec/nido-browser-companion/"):
            rel = b.lstrip("/")
            if not any((root / rel).is_file() for root in package_file_roots):
                raise AssertionError(f"{source_label}: owned osBridge missing in packages/*/files/: {b}")

    if "upstreamRepo" in adapter:
        repo = adapter["upstreamRepo"]
        if not isinstance(repo, str) or "/" not in repo:
            raise AssertionError(f"{source_label}: invalid upstreamRepo {repo!r}")


def validate_repo(repo_root: Path) -> None:
    validate_contract_schemas(repo_root)
    settings_files = repo_root / "packages" / "nido-desktop-settings" / "files"
    host_json = settings_files / "usr" / "share" / "nido-app-contract" / "host.json"
    validate_host_descriptor(host_json)

    apps_dir = settings_files / "usr" / "share" / "nido-agent" / "apps"
    package_roots = [
        settings_files,
        repo_root / "packages" / "nidooffice-desktop" / "files",
        repo_root / "packages" / "nidoagent-desktop" / "files",
    ]
    seen_apps: set[str] = set()
    for mf in sorted(apps_dir.glob("*/manifest.json")):
        data = json.loads(mf.read_text(encoding="utf-8"))
        seen_apps.add(str(data.get("appId") or mf.parent.name))
        validate_adapter_block(data, str(mf), package_file_roots=package_roots)

    missing_apps = EXPECTED_APPS - seen_apps
    if missing_apps:
        raise AssertionError(f"Missing expected app manifests: {sorted(missing_apps)}")

    gen_path = settings_files / "usr" / "lib" / "systemd" / "user-environment-generators" / "65-nido-app-contract"
    prof_path = settings_files / "etc" / "profile.d" / "65-nido-app-contract.sh"
    doc_path = repo_root / "docs" / "APP_INTEGRATION_CONTRACT.md"

    for p in (gen_path, prof_path, doc_path):
        if not p.is_file():
            raise AssertionError(f"Missing contract file: {p}")

    gen_vars = {
        m.group(1)
        for m in re.finditer(r"emit_if_unset\s+(NIDO_HOST_[A-Z0-9_]+)", gen_path.read_text(encoding="utf-8"))
    }
    if not gen_vars:
        raise AssertionError(f"No NIDO_HOST_* variables found in {gen_path}")

    prof_text = prof_path.read_text(encoding="utf-8")
    prof_vars = {m.group(1) for m in re.finditer(r":\s+\"\$\{(NIDO_HOST_[A-Z0-9_]+):=", prof_text)}
    if gen_vars != prof_vars:
        raise AssertionError(
            f"Generator vs profile.d env mismatch: only_gen={sorted(gen_vars - prof_vars)}, only_prof={sorted(prof_vars - gen_vars)}"
        )

    doc_vars = set(ENV_NAME_RE.findall(doc_path.read_text(encoding="utf-8")))
    undoc = sorted(gen_vars - doc_vars)
    if undoc:
        raise AssertionError(f"Undocumented NIDO_HOST_* variables in {doc_path}: {undoc}")


def run_self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="nido-adapter-val-") as td:
        tmp = Path(td)
        valid_manifest = {
            "appId": "demo",
            "adapter": {
                "contractVersion": 1,
                "distribution": "upstream-release",
                "channels": ["cli-json"],
                "hostCapabilities": ["locale-sync"],
                "osBridges": [],
                "upstreamRepo": "stevedat/demo-releases",
            },
        }
        validate_adapter_block(valid_manifest, "demo.json")

        for label, bad_adapter in (
            ("bad_ver", {**valid_manifest["adapter"], "contractVersion": 2}),
            ("bad_dist", {**valid_manifest["adapter"], "distribution": "custom-fork"}),
            ("bad_chan", {**valid_manifest["adapter"], "channels": ["unknown-ipc"]}),
            ("missing", None),
        ):
            bad = {"appId": "bad"} if bad_adapter is None else {"appId": "bad", "adapter": bad_adapter}
            try:
                validate_adapter_block(bad, label)
            except AssertionError:
                pass
            else:
                raise AssertionError(f"Expected validation error for {label}")

        desc = tmp / "host.json"
        desc.write_text('{"contractVersion": 2}', encoding="utf-8")
        try:
            validate_host_descriptor(desc)
        except AssertionError:
            pass
        else:
            raise AssertionError("Expected host descriptor version error")

    print("validate_app_adapters self-test passed.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate NidoOS App Integration Contract (v1) manifests & bridges.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    validate_repo(args.repo_root.resolve())
    print("App adapter manifests, Host Contract v1 descriptor & env parity validated (7/7 apps).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
