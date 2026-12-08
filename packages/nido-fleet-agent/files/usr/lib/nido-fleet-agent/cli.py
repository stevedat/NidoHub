"""CLI entrypoint for `nido-fleet`."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from agent import FleetAgent, FleetAgentError  # noqa: E402
from crypto_utils import canonical_json_bytes, generate_ed25519_keypair, sign_bytes, verify_signature  # noqa: E402
from inventory import collect_inventory  # noqa: E402
from policy_applier import PolicyApplier  # noqa: E402


def run_self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="nido-fleet-test-") as td:
        root = Path(td)
        priv = root / "srv.key"
        pub = root / "srv.pub"
        _, pub_pem = generate_ed25519_keypair(priv, pub)

        payload = {
            "managed": True,
            "orgId": "org_1",
            "orgName": "School Demo",
            "fleetGroup": "Lab-01",
            "policyRevision": 7,
            "skipOnboarding": True,
            "ai": {"mode": "managed-proxy", "proxyUrl": "https://fleet.local/v1"},
            "network": {"profile": "lab"},
            "usbStorage": "read-only",
            "examMode": {"active": True, "reason": "Midterm"},
        }
        sig = sign_bytes(priv, canonical_json_bytes(payload))
        assert verify_signature(pub_pem, canonical_json_bytes(payload), sig) is True
        tampered = dict(payload, policyRevision=8)
        assert verify_signature(pub_pem, canonical_json_bytes(tampered), sig) is False

        agent = FleetAgent(root_dir=root, dry_run=True)
        # Production mode must reject plaintext http:// URLs by default
        try:
            agent.enroll("http://insecure.school.local", "tok_test")
            raise AssertionError("Expected http:// enrollment to be rejected without --allow-insecure-http")
        except FleetAgentError:
            pass

        # Active managed-proxy writes root-only 0600 device token inside 0700 dir and deletes legacy 0644 token
        legacy_tok = root / "run/ubuntu-nido/ai-session.token"
        legacy_tok.parent.mkdir(parents=True, exist_ok=True)
        legacy_tok.write_text("stale_world_readable\n", encoding="utf-8")
        legacy_tok.chmod(0o644)
        res_proxy = agent.applier.apply(
            {**payload, "examMode": {"active": False}, "ai": {"mode": "managed-proxy", "proxyUrl": "https://fleet.local/v1"}},
            session_token="root_only_tok_123",
            apply_packages=False,
        )
        assert res_proxy["ok"] is True
        ftok = root / "run/ubuntu-nido/fleet/ai-session.token"
        assert ftok.is_file() and (ftok.stat().st_mode & 0o777) == 0o600
        assert (ftok.parent.stat().st_mode & 0o777) == 0o700
        assert not legacy_tok.exists(), "Legacy world-readable token must be removed"

        res = agent.applier.apply(payload, session_token="tok_should_not_persist", apply_packages=False)
        assert res["ok"] is True
        assert res["examModeActive"] is True
        assert res["aiMode"] == "disabled"
        assert res["networkProfile"] == "exam"
        assert res["usbStorage"] == "block"
        assert (root / "etc/ubuntu-nido/managed-policy.json").is_file()
        assert (root / "etc/ubuntu-nido/ai-disabled").is_file()
        assert not ftok.exists()
        assert (root / "etc/dconf/db/local.d/locks/50-nido-managed").is_file()
        assert (root / "etc/udev/rules.d/90-nido-usb-policy.rules").is_file()

        inv = collect_inventory(root)
        assert inv["examModeActive"] is True and inv["policyRevision"] == 7

    print("nido-fleet self-test passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nido-fleet", description="NidoOS Fleet & Lab Endpoint Agent")
    p.add_argument("--root", type=Path, default=Path("/"), help="Filesystem root override (for tests)")
    p.add_argument("--config-dir", type=Path, default=None)
    p.add_argument("--state-dir", type=Path, default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--allow-insecure-http", action="store_true", help="Development only: permit plaintext http:// fleet server URLs")
    p.add_argument("--json", action="store_true", help="Emit structured JSON output")
    sub = p.add_subparsers(dest="cmd")

    pe = sub.add_parser("enroll", help="Enroll device with NidoOS Fleet Server")
    pe.add_argument("--server", required=True)
    pe.add_argument("--token", default="", help="Enrollment token (or pass --token-stdin)")
    pe.add_argument("--token-stdin", action="store_true", help="Read enrollment token safely from stdin")
    pe.add_argument("--group", default="")
    pe.add_argument("--hostname", default=None)
    pe.add_argument("--ca-file", default=None)
    pe.add_argument("--apply-packages", action="store_true")
    pe.add_argument("--json", action="store_true")

    ps = sub.add_parser("sync", help="Sync inventory and policy once")
    ps.add_argument("--no-packages", action="store_true")
    ps.add_argument("--json", action="store_true")

    pu = sub.add_parser("unenroll", help="Leave Fleet Server and revert managed policies")
    pu.add_argument("--json", action="store_true")
    pst = sub.add_parser("status", help="Show enrollment and compliance status")
    pst.add_argument("--json", action="store_true")

    pa = sub.add_parser("apply-local", help="Apply a local policy JSON file (root/testing)")
    pa.add_argument("policy_file", type=Path)
    pa.add_argument("--no-packages", action="store_true")
    pa.add_argument("--json", action="store_true")

    pd = sub.add_parser("daemon", help="Run continuous pull-based management daemon")
    pd.add_argument("--interval", type=int, default=30)
    pd.add_argument("--max-iterations", type=int, default=None)

    sub.add_parser("self-test", help="Run built-in unit self-test")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "self-test":
        return run_self_test()

    agent = FleetAgent(
        config_dir=args.config_dir,
        state_dir=args.state_dir,
        root_dir=args.root,
        dry_run=bool(args.dry_run),
        allow_insecure_http=bool(args.allow_insecure_http),
    )

    try:
        if args.cmd == "enroll":
            raw_tok = sys.stdin.readline().strip() if bool(args.token_stdin) else str(args.token or "").strip()
            if not raw_tok:
                raise FleetAgentError("Missing enrollment token (pass --token or --token-stdin).")
            out = agent.enroll(
                server_url=args.server,
                enroll_token=raw_tok,
                group_hint=args.group,
                hostname=args.hostname,
                ca_file=args.ca_file,
                apply_packages=bool(args.apply_packages),
            )
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "sync":
            out = agent.sync_once(apply_packages=not bool(args.no_packages))
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "unenroll":
            out = agent.unenroll()
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "status":
            inv = collect_inventory(args.root)
            dev = agent.load_device_config() if agent.is_enrolled() else {"enrolled": False}
            print(json.dumps({"enrolled": agent.is_enrolled(), "device": dev, "inventory": inv}, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "apply-local":
            raw = json.loads(args.policy_file.read_text(encoding="utf-8"))
            res = PolicyApplier(root_dir=args.root, dry_run=bool(args.dry_run)).apply(
                raw, apply_packages=not bool(args.no_packages)
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["ok"] else 1
        if args.cmd == "daemon":
            return agent.run_daemon(poll_interval=args.interval, max_iterations=args.max_iterations)
    except FleetAgentError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
