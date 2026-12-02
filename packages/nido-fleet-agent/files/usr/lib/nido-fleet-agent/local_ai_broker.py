"""Privileged Local AI Broker for shared multi-user NidoOS workstations.

Keeps the server-issued device AI session token readable ONLY by root (`0600` under
`/run/ubuntu-nido/fleet/ai-session.token`) and provisions per-user `0600` local tokens
into each active user's runtime directory (`/run/user/<uid>/nido-ai-broker.token`).
"""

from __future__ import annotations

import ctypes
import hmac
import http.server
import json
import os
import secrets
import select
import socket
import socketserver
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from policy_applier import atomic_write_text

DEFAULT_BROKER_PORT = 18095
IGNORED_SESSION_USERS = frozenset({"root", "gdm", "lightdm", "sddm", "nobody"})


def _chat_completion_to_sse(payload: dict[str, Any]) -> bytes:
    """Convert an OpenAI chat.completion JSON response into compliant OpenAI SSE chunks + [DONE]."""
    comp_id = str(payload.get("id") or f"chatcmpl-nido-{int(time.time())}")
    created = int(payload.get("created") or int(time.time()))
    model = str(payload.get("model") or "nido-edu-default")
    choices = payload.get("choices") if isinstance(payload.get("choices"), list) else []
    content = ""
    finish_reason = "stop"
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") if isinstance(choices[0].get("message"), dict) else {}
        content = str(msg.get("content") or "")
        finish_reason = str(choices[0].get("finish_reason") or "stop")
    chunk1 = {
        "id": comp_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}],
    }
    chunk2: dict[str, Any] = {
        "id": comp_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
    }
    if isinstance(payload.get("usage"), dict):
        chunk2["usage"] = payload["usage"]
    lines = [
        f"data: {json.dumps(chunk1, ensure_ascii=False)}\n\n",
        f"data: {json.dumps(chunk2, ensure_ascii=False)}\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(lines).encode("utf-8")


class _ThreadedBrokerServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LocalAiBroker:
    """Loopback privileged proxy authenticating local desktop users via 0600 per-user tokens."""

    def __init__(
        self,
        *,
        root_dir: Path = Path("/"),
        upstream_proxy_url: str = "",
        device_token_path: Path | None = None,
        ctl_socket_path: Path | None = None,
        ca_file: str | None = None,
        allow_insecure_http: bool = False,
        host: str = "127.0.0.1",
        port: int = DEFAULT_BROKER_PORT,
    ) -> None:
        self.root = Path(root_dir)
        self.upstream_proxy_url = upstream_proxy_url.strip().rstrip("/")
        self.device_token_path = device_token_path or (self.root / "run/ubuntu-nido/fleet/ai-session.token")
        self.ctl_socket_path = Path(ctl_socket_path) if ctl_socket_path else (self.root / "run/ubuntu-nido/fleet/broker-ctl.sock")
        self.ca_file = ca_file
        self.allow_insecure_http = allow_insecure_http
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._user_tokens: dict[str, dict[str, Any]] = {}
        self._token_files: list[Path] = []
        self._srv: _ThreadedBrokerServer | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ctl_sock: socket.socket | None = None
        self._ctl_thread: threading.Thread | None = None
        self._watch_thread: threading.Thread | None = None

    def update_upstream(self, upstream_proxy_url: str, *, ca_file: str | None = None, allow_insecure_http: bool | None = None) -> None:
        with self._lock:
            self.upstream_proxy_url = upstream_proxy_url.strip().rstrip("/")
            if ca_file is not None:
                self.ca_file = ca_file
            if allow_insecure_http is not None:
                self.allow_insecure_http = allow_insecure_http

    def provision_user_token(
        self,
        *,
        uid: int,
        username: str,
        runtime_dir: Path | None = None,
    ) -> tuple[str, Path]:
        """Mint or rotate an in-memory local user token and write `0600` file for that user."""
        rdir = Path(runtime_dir) if runtime_dir else (self.root / f"run/user/{int(uid)}")
        rdir.mkdir(parents=True, exist_ok=True)
        tok = f"nidobrk_{secrets.token_urlsafe(24)}"
        tok_file = rdir / "nido-ai-broker.token"
        atomic_write_text(tok_file, tok + "\n", mode=0o600)
        if os.geteuid() == 0:
            try:
                import pwd

                pw = pwd.getpwuid(int(uid))
                os.chown(tok_file, pw.pw_uid, pw.pw_gid)
            except (KeyError, OSError):
                pass
        with self._lock:
            # Remove any stale token for same uid+runtime
            stale = [k for k, v in self._user_tokens.items() if v.get("uid") == int(uid) and v.get("path") == str(tok_file)]
            for k in stale:
                self._user_tokens.pop(k, None)
            self._user_tokens[tok] = {"uid": int(uid), "username": username, "path": str(tok_file)}
            if tok_file not in self._token_files:
                self._token_files.append(tok_file)
        return tok, tok_file

    def revoke_user_tokens(self, *, uid: int, runtime_dir: Path | None = None) -> int:
        """Immediately revoke all tokens for `uid` in memory and remove its runtime token file."""
        target_uid = int(uid)
        rdir = Path(runtime_dir) if runtime_dir else (self.root / f"run/user/{target_uid}")
        tok_file = rdir / "nido-ai-broker.token"
        with self._lock:
            stale = [k for k, v in self._user_tokens.items() if v.get("uid") == target_uid]
            for k in stale:
                self._user_tokens.pop(k, None)
            self._token_files = [p for p in self._token_files if p != tok_file]
        try:
            if tok_file.exists():
                tok_file.unlink()
        except OSError:
            pass
        return len(stale)

    def sync_logged_in_users(self) -> list[Path]:
        """Provision tokens for active `/run/user/<uid>` directories and prune vanished UIDs."""
        run_user_root = self.root / "run/user"
        if self._is_exam_or_disabled() or not self._read_device_token():
            return []

        # Prune in-memory tokens for runtime directories that no longer exist
        vanished: list[tuple[int, Path]] = []
        with self._lock:
            for info in self._user_tokens.values():
                p = Path(str(info.get("path") or ""))
                if p.parent.parent == run_user_root and not p.parent.is_dir():
                    vanished.append((int(info["uid"]), p.parent))
        for v_uid, v_dir in vanished:
            self.revoke_user_tokens(uid=v_uid, runtime_dir=v_dir)

        created: list[Path] = []
        if not run_user_root.is_dir():
            return created
        for entry in sorted(run_user_root.iterdir()):
            if not entry.is_dir() or not entry.name.isdigit():
                continue
            uid = int(entry.name)
            if uid <= 0:
                continue
            uname = f"uid-{uid}"
            try:
                import pwd

                uname = pwd.getpwuid(uid).pw_name
            except KeyError:
                pass
            if uname in IGNORED_SESSION_USERS:
                continue
            tok_file = entry / "nido-ai-broker.token"
            with self._lock:
                tracked = any(v.get("path") == str(tok_file) for v in self._user_tokens.values())
            if tok_file.is_file() and tracked and (tok_file.stat().st_mode & 0o077) == 0:
                continue
            _, p = self.provision_user_token(uid=uid, username=uname, runtime_dir=entry)
            created.append(p)
        return created

    def revoke_all_user_tokens(self) -> None:
        """Immediately revoke all per-user tokens in memory and delete their runtime files."""
        with self._lock:
            self._user_tokens.clear()
            files = list(self._token_files)
            self._token_files.clear()
        for f in files:
            try:
                if f.exists():
                    f.unlink()
            except OSError:
                pass
        run_user_root = self.root / "run/user"
        if run_user_root.is_dir():
            for p in run_user_root.glob("*/nido-ai-broker.token"):
                try:
                    p.unlink()
                except OSError:
                    pass

    def _authenticate_user(self, auth_header: str) -> dict[str, Any] | None:
        raw = (auth_header or "").strip()
        if not raw.lower().startswith("bearer "):
            return None
        tok = raw[7:].strip()
        if not tok:
            return None
        with self._lock:
            for stored_tok, info in self._user_tokens.items():
                if hmac.compare_digest(tok, stored_tok):
                    return dict(info)
        return None

    def _is_exam_or_disabled(self) -> bool:
        if (self.root / "etc/ubuntu-nido/ai-disabled").exists():
            return True
        pol_path = self.root / "etc/ubuntu-nido/managed-policy.json"
        if pol_path.is_file():
            try:
                pol = json.loads(pol_path.read_text(encoding="utf-8"))
                if bool((pol.get("examMode") or {}).get("active", False)):
                    return True
                if str((pol.get("ai") or {}).get("mode") or "") == "disabled":
                    return True
            except Exception:
                return True
        return False

    def _read_device_token(self) -> str:
        if not self.device_token_path.is_file():
            return ""
        mode = self.device_token_path.stat().st_mode & 0o777
        if (mode & 0o077) != 0:
            # Fail-closed if device token permissions ever became readable by group/others
            return ""
        return self.device_token_path.read_text(encoding="utf-8").strip()

    def _forward(self, method: str, subpath: str, auth_header: str, body: bytes | None = None) -> tuple[int, dict[str, Any]]:
        caller = self._authenticate_user(auth_header)
        if caller is None:
            return 401, {"error": {"code": "invalid_local_token", "message": "Unauthorized local broker token."}}
        if self._is_exam_or_disabled():
            return 403, {"error": {"code": "exam_mode_active", "message": "AI is disabled by root policy or Exam Mode."}}

        dev_tok = self._read_device_token()
        if not dev_tok:
            return 503, {"error": {"code": "device_token_missing", "message": "Root device AI session token unavailable or insecure."}}

        with self._lock:
            base = self.upstream_proxy_url
            ca_file = self.ca_file
            allow_http = self.allow_insecure_http

        if not base:
            return 503, {"error": {"code": "upstream_unconfigured", "message": "Broker upstream proxyUrl is unset."}}
        if base.startswith("http://") and not allow_http:
            return 502, {"error": {"code": "insecure_upstream_rejected", "message": "Org AI Proxy URL must use HTTPS."}}
        if not base.startswith(("https://", "http://")):
            return 502, {"error": {"code": "invalid_upstream_url", "message": "Invalid upstream URL scheme."}}

        base_clean = base[:-3] if base.endswith("/v1") else base
        target = f"{base_clean}{subpath}"
        headers = {
            "Authorization": f"Bearer {dev_tok}",
            "X-Nido-Local-User": str(caller.get("username") or "unknown"),
            "Content-Type": "application/json",
        }
        req = urllib.request.Request(target, data=body, headers=headers, method=method)
        ctx = ssl.create_default_context(cafile=ca_file) if (target.startswith("https://") and ca_file) else None
        try:
            with urllib.request.urlopen(req, timeout=30.0, context=ctx) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except Exception:
                return exc.code, {"error": {"code": "upstream_http_error", "message": f"HTTP {exc.code}"}}
        except Exception as exc:
            return 502, {"error": {"code": "upstream_unreachable", "message": str(exc)}}

    def _resolve_session_uid(self, req: dict[str, Any]) -> tuple[int | None, str]:
        user = str(req.get("user") or "").strip()
        raw_uid = req.get("uid")
        if raw_uid is not None:
            try:
                uid = int(raw_uid)
                return uid, user or f"uid-{uid}"
            except (TypeError, ValueError):
                return None, user
        if not user or user in IGNORED_SESSION_USERS:
            return None, user
        try:
            import pwd

            pw = pwd.getpwnam(user)
            return int(pw.pw_uid), user
        except KeyError:
            return None, user

    def _handle_ctl_request(self, req: dict[str, Any]) -> dict[str, Any]:
        action = str(req.get("action") or "").strip()
        if action == "status":
            with self._lock:
                count = len(self._user_tokens)
            return {"ok": True, "activeUsers": count, "disabled": self._is_exam_or_disabled()}

        if action == "sync_users":
            if self._is_exam_or_disabled():
                self.revoke_all_user_tokens()
                return {"ok": True, "created": []}
            created = self.sync_logged_in_users()
            return {"ok": True, "created": [str(p) for p in created]}

        uid, username = self._resolve_session_uid(req)
        raw_rdir = str(req.get("runtimeDir") or "").strip()
        rdir = Path(raw_rdir) if raw_rdir else None

        if action == "open_session":
            if uid is None or uid <= 0 or username in IGNORED_SESSION_USERS:
                return {"ok": True, "ignored": True}
            if self._is_exam_or_disabled() or not self._read_device_token():
                self.revoke_user_tokens(uid=uid, runtime_dir=rdir)
                return {"ok": False, "reason": "ai_disabled_or_no_device_token"}
            _, tok_file = self.provision_user_token(uid=uid, username=username, runtime_dir=rdir)
            return {"ok": True, "uid": uid, "path": str(tok_file)}

        if action == "close_session":
            if uid is None or uid <= 0:
                return {"ok": True, "ignored": True, "revoked": 0}
            revoked = self.revoke_user_tokens(uid=uid, runtime_dir=rdir)
            return {"ok": True, "uid": uid, "revoked": revoked}

        return {"ok": False, "error": f"unknown action: {action}"}

    def _start_ctl_socket(self) -> None:
        sock_path = self.ctl_socket_path
        if len(str(sock_path).encode("utf-8")) >= 100:
            return
        sock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(sock_path.parent, 0o700)
        except OSError:
            pass
        try:
            if sock_path.exists() or sock_path.is_symlink():
                sock_path.unlink()
        except OSError:
            pass
        srv_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            srv_sock.bind(str(sock_path))
            os.chmod(sock_path, 0o600)
            srv_sock.listen(16)
            srv_sock.settimeout(0.5)
        except OSError:
            srv_sock.close()
            return
        self._ctl_sock = srv_sock
        self._ctl_thread = threading.Thread(target=self._ctl_loop, daemon=True)
        self._ctl_thread.start()

    def _ctl_loop(self) -> None:
        sock_obj = self._ctl_sock
        if sock_obj is None:
            return
        while not self._stop_event.is_set():
            try:
                conn, _ = sock_obj.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(1.0)
                buf = b""
                while len(buf) < 16384:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    if b"\n" in buf:
                        break
                line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
                if not line:
                    resp = {"ok": False, "error": "empty_request"}
                else:
                    req = json.loads(line)
                    resp = self._handle_ctl_request(req if isinstance(req, dict) else {})
            except Exception as exc:
                resp = {"ok": False, "error": str(exc)}
            try:
                conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _reconcile_run_user_dir(self) -> None:
        if self._is_exam_or_disabled():
            self.revoke_all_user_tokens()
        else:
            self.sync_logged_in_users()

    def _watch_run_user_loop(self) -> None:
        run_user_root = self.root / "run/user"
        ifd = -1
        libc = None
        if sys.platform.startswith("linux"):
            try:
                libc = ctypes.CDLL("libc.so.6", use_errno=True)
                libc.inotify_init1.argtypes = [ctypes.c_int]
                libc.inotify_init1.restype = ctypes.c_int
                libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
                libc.inotify_add_watch.restype = ctypes.c_int
                flags = getattr(os, "O_NONBLOCK", 0o4000) | getattr(os, "O_CLOEXEC", 0o2000000)
                cand_fd = libc.inotify_init1(flags)
                if cand_fd >= 0:
                    ifd = cand_fd
            except Exception:
                ifd = -1

        try:
            if ifd >= 0 and libc is not None:
                wd = -1
                mask = 0x100 | 0x200 | 0x40 | 0x80  # IN_CREATE | IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO
                while not self._stop_event.is_set():
                    if wd < 0:
                        if run_user_root.is_dir():
                            wd = libc.inotify_add_watch(ifd, str(run_user_root).encode("utf-8"), mask)
                            self._reconcile_run_user_dir()
                        if wd < 0:
                            self._stop_event.wait(0.25)
                            continue
                    rlist, _, _ = select.select([ifd], [], [], 0.5)
                    if self._stop_event.is_set():
                        break
                    if rlist:
                        while True:
                            try:
                                data = os.read(ifd, 4096)
                                if not data:
                                    break
                            except BlockingIOError:
                                break
                            except OSError:
                                break
                        self._reconcile_run_user_dir()
            else:
                while not self._stop_event.is_set():
                    self._reconcile_run_user_dir()
                    self._stop_event.wait(0.25)
        finally:
            if ifd >= 0:
                try:
                    os.close(ifd)
                except OSError:
                    pass

    def start(self) -> int:
        if self._srv is not None:
            return int(self._srv.server_address[1])
        broker = self
        self._stop_event.clear()

        class _Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _reply(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _reply_sse(self, code: int, sse_bytes: bytes) -> None:
                self.send_response(code)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Content-Length", str(len(sse_bytes)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(sse_bytes)

            def do_GET(self) -> None:
                if self.path == "/healthz":
                    return self._reply(200, {"ok": True, "service": "nido-ai-broker"})
                if self.path == "/v1/models":
                    st, pay = broker._forward("GET", "/v1/models", self.headers.get("Authorization") or "")
                    return self._reply(st, pay)
                return self._reply(404, {"error": {"code": "not_found"}})

            def do_POST(self) -> None:
                if self.path == "/v1/chat/completions":
                    ln = int(self.headers.get("Content-Length") or 0)
                    if ln > 2 * 1024 * 1024:
                        return self._reply(413, {"error": {"code": "payload_too_large"}})
                    raw = self.rfile.read(ln) if ln > 0 else b"{}"
                    want_stream = False
                    fwd_body = raw
                    try:
                        parsed_req = json.loads(raw.decode("utf-8"))
                        if isinstance(parsed_req, dict) and parsed_req.get("stream"):
                            want_stream = True
                            parsed_req["stream"] = False
                            fwd_body = json.dumps(parsed_req, ensure_ascii=False).encode("utf-8")
                    except Exception:
                        pass
                    st, pay = broker._forward("POST", "/v1/chat/completions", self.headers.get("Authorization") or "", body=fwd_body)
                    if st == 200 and want_stream and isinstance(pay, dict) and isinstance(pay.get("choices"), list):
                        return self._reply_sse(200, _chat_completion_to_sse(pay))
                    return self._reply(st, pay)
                return self._reply(404, {"error": {"code": "not_found"}})

        self._srv = _ThreadedBrokerServer((self.host, self.port), _Handler)
        self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._thread.start()
        self._start_ctl_socket()
        self._reconcile_run_user_dir()
        self._watch_thread = threading.Thread(target=self._watch_run_user_loop, daemon=True)
        self._watch_thread.start()
        return int(self._srv.server_address[1])

    def stop(self) -> None:
        self._stop_event.set()
        if self._ctl_sock is not None:
            try:
                self._ctl_sock.close()
            except OSError:
                pass
            self._ctl_sock = None
        if self._ctl_thread is not None:
            self._ctl_thread.join(timeout=1.0)
            self._ctl_thread = None
        if self._watch_thread is not None:
            self._watch_thread.join(timeout=1.0)
            self._watch_thread = None
        try:
            if self.ctl_socket_path.exists():
                self.ctl_socket_path.unlink()
        except OSError:
            pass
        if self._srv is not None:
            try:
                self._srv.shutdown()
                self._srv.server_close()
            except Exception:
                pass
            self._srv = None
        self.revoke_all_user_tokens()
