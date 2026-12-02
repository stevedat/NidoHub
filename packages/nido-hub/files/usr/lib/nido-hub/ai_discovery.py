#!/usr/bin/env python3
"""Hardware-aware AI discovery, live verification, and local Ollama onboarding for NidoHub."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

OLLAMA_RELEASES_API = "https://api.github.com/repos/ollama/ollama/releases/latest"
OLLAMA_DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"

VISION_MODEL_PATTERNS = (
    "gemma3",
    "qwen2.5vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "qwen3vl",
    "llama3.2-vision",
    "llama4",
    "llava",
    "minicpm-v",
    "moondream",
    "pixtral",
    "internvl",
    "bakllava",
    "mistral-small3.1",
)

ProgressCallback = Callable[[int, str], None]


@dataclass(frozen=True)
class HardwareProfile:
    arch: str
    cpu_cores: int
    ram_gb: float
    free_disk_gb: float
    gpu_name: str
    gpu_vram_gb: float
    tier: str  # "cloud-first" | "hybrid" | "local-pro"


@dataclass(frozen=True)
class RecommendedLocalModel:
    id: str
    label: str
    size_gb: float
    min_ram_gb: float
    supports_vision: bool
    recommended: bool
    fits_hardware: bool
    reason_vi: str


def normalize_linux_arch(raw_arch: str | None = None) -> str:
    val = (raw_arch or platform.machine() or "").strip().lower()
    if val in ("x86_64", "amd64"):
        return "amd64"
    if val in ("aarch64", "arm64"):
        return "arm64"
    return val or "amd64"


def is_vision_model(model_name: str) -> bool:
    low = model_name.strip().lower()
    if not low:
        return False
    # gemma3:1b is text-only; gemma3:4b/12b/27b are multimodal vision-capable
    if low.startswith("gemma3:1b"):
        return False
    return any(tok in low for tok in VISION_MODEL_PATTERNS)


def classify_hardware_tier(ram_gb: float, gpu_vram_gb: float, free_disk_gb: float) -> str:
    if free_disk_gb < 6.0:
        return "cloud-first"
    if gpu_vram_gb >= 10.0 or ram_gb >= 22.0:
        return "local-pro"
    if gpu_vram_gb >= 4.0 or ram_gb >= 7.5:
        return "hybrid"
    return "cloud-first"


def _read_ram_gb() -> float:
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 * 1024), 1)
        except Exception:
            pass
    if shutil.which("sysctl"):
        try:
            res = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip().isdigit():
                return round(int(res.stdout.strip()) / (1024**3), 1)
        except Exception:
            pass
    return 4.0


def _detect_gpu() -> tuple[str, float]:
    # 1. NVIDIA GPU via nvidia-smi (exact VRAM)
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                line = res.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 2:
                    vram_gb = round(float(parts[1]) / 1024.0, 1)
                    return parts[0], vram_gb
        except Exception:
            pass

    # 2. PCI GPU check via lspci (AMD / Intel / virtual GPU)
    if shutil.which("lspci"):
        try:
            res = subprocess.run(
                ["lspci"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    low = line.lower()
                    if any(k in low for k in ("vga compatible", "3d controller", "display controller")):
                        desc = line.split(":", 2)[-1].strip()
                        if any(v in low for v in ("virtio", "qxl", "bochs", "vmware", "virtualbox")):
                            return f"{desc} (VM)", 0.0
                        return desc[:64], 0.0
        except Exception:
            pass

    return "", 0.0


def detect_hardware(home_dir: Path | None = None) -> HardwareProfile:
    target_dir = home_dir or Path.home()
    ram_gb = _read_ram_gb()
    cores = os.cpu_count() or 2
    try:
        usage = shutil.disk_usage(str(target_dir if target_dir.exists() else Path("/")))
        free_gb = round(usage.free / (1024**3), 1)
    except OSError:
        free_gb = 10.0
    gpu_name, gpu_vram_gb = _detect_gpu()
    tier = classify_hardware_tier(ram_gb, gpu_vram_gb, free_gb)
    return HardwareProfile(
        arch=normalize_linux_arch(),
        cpu_cores=cores,
        ram_gb=ram_gb,
        free_disk_gb=free_gb,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram_gb,
        tier=tier,
    )


def detect_hardware_fast(home_dir: Path | None = None) -> HardwareProfile:
    """Return instant CPU/RAM/disk hardware profile without spawning GPU probes."""
    target_dir = home_dir or Path.home()
    ram_gb = _read_ram_gb()
    cores = os.cpu_count() or 2
    try:
        usage = shutil.disk_usage(str(target_dir if target_dir.exists() else Path("/")))
        free_gb = round(usage.free / (1024**3), 1)
    except OSError:
        free_gb = 10.0
    tier = classify_hardware_tier(ram_gb, 0.0, free_gb)
    return HardwareProfile(
        arch=normalize_linux_arch(),
        cpu_cores=cores,
        ram_gb=ram_gb,
        free_disk_gb=free_gb,
        gpu_name="",
        gpu_vram_gb=0.0,
        tier=tier,
    )


def resolve_ollama_binary(home_dir: Path | None = None) -> str | None:
    home = home_dir or Path.home()
    candidates = [
        home / ".local" / "bin" / "ollama",
        home / ".local" / "share" / "nido" / "ollama" / "bin" / "ollama",
        Path("/usr/local/bin/ollama"),
        Path("/usr/bin/ollama"),
    ]
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return shutil.which("ollama")


def _http_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 0.7,
) -> tuple[int, Any, str]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "NidoHub-AI/1.0", **(headers or {})},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw), ""
            except Exception:
                return resp.status, None, raw[:180]
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return exc.code, None, body or str(exc)
    except Exception as exc:
        return 0, None, str(exc)


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 2.5,
) -> tuple[int, Any, str]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": "NidoHub-AI/1.0",
            "Content-Type": "application/json",
            **(headers or {}),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw), ""
            except Exception:
                return resp.status, None, raw[:180]
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return exc.code, None, err_body or str(exc)
    except Exception as exc:
        return 0, None, str(exc)


def unload_ollama_models(
    http_getter: Callable[[str, dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
    http_poster: Callable[[str, dict[str, Any], dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
) -> tuple[bool, list[str], str]:
    """Immediately evict loaded Ollama model weights from RAM/VRAM via keep_alive=0 (loopback only)."""
    getter = http_getter or _http_json
    poster = http_poster or _http_post_json
    st, data, _ = getter("http://127.0.0.1:11434/api/ps", None, 0.5)
    if st != 200 or not isinstance(data, dict):
        return True, [], "Ollama hiện không chạy trên máy."
    raw_models = data.get("models")
    if not isinstance(raw_models, list) or not raw_models:
        return True, [], "Không có mô hình Ollama nào đang nạp trong RAM."

    unloaded: list[str] = []
    failed: list[str] = []
    freed_bytes = 0
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if not name:
            continue
        sz = item.get("size")
        if isinstance(sz, (int, float)) and sz > 0:
            freed_bytes += int(sz)
        st_p, _, _ = poster(
            "http://127.0.0.1:11434/api/generate",
            {"model": name, "keep_alive": 0},
            None,
            3.0,
        )
        if 200 <= st_p < 300:
            unloaded.append(name)
        else:
            failed.append(name)

    if unloaded and not failed:
        gib_note = f" (~{freed_bytes / (1024 ** 3):.1f} GB)" if freed_bytes >= 100 * 1024 * 1024 else ""
        return True, unloaded, f"Đã giải phóng RAM cho {', '.join(unloaded)}{gib_note}."
    if unloaded:
        return True, unloaded, f"Đã giải phóng {', '.join(unloaded)} (chưa dừng được: {', '.join(failed)})."
    if failed:
        return False, [], f"Chưa thể giải phóng RAM cho {', '.join(failed)}."
    return True, [], "Không có mô hình Ollama nào đang nạp trong RAM."


def probe_local_ai_runtimes(
    home_dir: Path | None = None,
    http_getter: Callable[[str, dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
) -> dict[str, Any]:
    """Detect Ollama, LM Studio, and llama.cpp locally with real model inventory."""
    getter = http_getter or _http_json
    ollama_bin = resolve_ollama_binary(home_dir)

    runtimes: list[dict[str, Any]] = []
    ollama_models: list[str] = []
    ollama_loaded_models: list[str] = []
    ollama_loaded_ram_mib = 0
    ollama_running = False

    # 1. Ollama (127.0.0.1:11434)
    st, data, _ = getter("http://127.0.0.1:11434/api/tags", None, 0.6)
    if st == 200 and isinstance(data, dict):
        ollama_running = True
        for m in data.get("models", []):
            if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip():
                ollama_models.append(m["name"].strip())
        # Probe /api/ps ONLY when Ollama is already reachable (<1ms loopback, 0 overhead otherwise)
        st_ps, data_ps, _ = getter("http://127.0.0.1:11434/api/ps", None, 0.35)
        if st_ps == 200 and isinstance(data_ps, dict):
            total_ps_bytes = 0
            for pm in data_ps.get("models", []):
                if not isinstance(pm, dict):
                    continue
                pname = str(pm.get("name") or pm.get("model") or "").strip()
                if pname:
                    ollama_loaded_models.append(pname)
                psz = pm.get("size")
                if isinstance(psz, (int, float)) and psz > 0:
                    total_ps_bytes += int(psz)
            ollama_loaded_ram_mib = total_ps_bytes // (1024 * 1024)
    if ollama_running:
        ol_state = "ready" if ollama_models else "installed-no-models"
    elif ollama_bin:
        ol_state = "installed-not-running"
    else:
        ol_state = "not-installed"
    runtimes.append(
        {
            "id": "ollama",
            "name": "Ollama",
            "baseUrl": OLLAMA_DEFAULT_BASE_URL,
            "binaryPath": ollama_bin or "",
            "installed": bool(ollama_bin) or ollama_running,
            "running": ollama_running,
            "state": ol_state,
            "models": ollama_models,
            "visionModels": [m for m in ollama_models if is_vision_model(m)],
            "loadedModels": ollama_loaded_models,
            "loadedRamMib": ollama_loaded_ram_mib,
        }
    )

    # 2. Other local OpenAI-compatible runtimes (LM Studio, llama.cpp)
    for rid, name, base_url in (
        ("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"),
        ("llamacpp", "llama.cpp Server", "http://127.0.0.1:8080/v1"),
    ):
        st_o, data_o, _ = getter(f"{base_url}/models", None, 0.45)
        if st_o == 200 and isinstance(data_o, dict):
            models = [
                str(m["id"]).strip()
                for m in data_o.get("data", [])
                if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"].strip()
            ]
            runtimes.append(
                {
                    "id": rid,
                    "name": name,
                    "baseUrl": base_url,
                    "binaryPath": "",
                    "installed": True,
                    "running": True,
                    "state": "ready" if models else "installed-no-models",
                    "models": models,
                    "visionModels": [m for m in models if is_vision_model(m)],
                }
            )

    all_models: list[str] = []
    all_vision: list[str] = []
    active_runtime = None
    for rt in runtimes:
        if rt["running"] and rt["models"]:
            if active_runtime is None:
                active_runtime = rt
            all_models.extend(rt["models"])
            all_vision.extend(rt["visionModels"])

    return {
        "ollama": runtimes[0],
        "runtimes": runtimes,
        "activeRuntime": active_runtime,
        "installedModels": all_models,
        "visionModels": all_vision,
        "hasReadyLocalModel": bool(all_models),
        "hasVisionLocalModel": bool(all_vision),
    }


def recommend_local_models(hw: HardwareProfile) -> list[RecommendedLocalModel]:
    """Return hardware-calibrated Ollama models with clear RAM/disk fit."""
    specs = [
        (
            "gemma3:4b",
            "Gemma 3 4B (Vision OCR + Tiếng Việt)",
            3.3,
            8.0,
            True,
            "Nhẹ, hỗ trợ cả đọc ảnh OCR cho NidoBox lẫn soạn thảo/tóm tắt NidoOffice.",
        ),
        (
            "qwen2.5:1.5b",
            "Qwen 2.5 1.5B (Siêu nhẹ · Chỉ văn bản)",
            1.0,
            4.0,
            False,
            "Dành cho máy RAM thấp (4–8 GB) khi cần chạy hoàn toàn offline (chỉ xử lý chữ).",
        ),
        (
            "qwen2.5:7b",
            "Qwen 2.5 7B (Tiếng Việt & Lập trình tốt)",
            4.7,
            12.0,
            False,
            "Chất lượng tiếng Việt & code tốt trên máy 12–16 GB RAM hoặc GPU 6–8 GB VRAM.",
        ),
        (
            "qwen2.5vl:7b",
            "Qwen 2.5 VL 7B (Vision OCR chuyên sâu)",
            6.0,
            16.0,
            True,
            "Nhận diện văn bản ảnh/tài liệu tiếng Việt độ chính xác cao 100% offline.",
        ),
        (
            "gemma3:12b",
            "Gemma 3 12B (Vision + Suy luận mạnh)",
            8.1,
            22.0,
            True,
            "Phù hợp máy trạm >= 24 GB RAM hoặc GPU >= 12 GB VRAM.",
        ),
    ]
    effective_mem = max(hw.ram_gb, hw.gpu_vram_gb * 1.4)
    out: list[RecommendedLocalModel] = []
    for mid, label, size_gb, min_ram, vision, reason in specs:
        fits = effective_mem >= (min_ram - 0.5) and hw.free_disk_gb >= (size_gb + 3.0)
        if hw.tier == "local-pro":
            rec = mid in ("qwen2.5vl:7b", "gemma3:12b")
        elif hw.tier == "hybrid":
            rec = mid in ("gemma3:4b", "qwen2.5:7b")
        else:
            rec = mid == "qwen2.5:1.5b" and fits
        out.append(
            RecommendedLocalModel(
                id=mid,
                label=label,
                size_gb=size_gb,
                min_ram_gb=min_ram,
                supports_vision=vision,
                recommended=rec,
                fits_hardware=fits,
                reason_vi=reason,
            )
        )
    out.sort(key=lambda m: (not m.recommended, not m.fits_hardware, m.size_gb))
    return out


def live_verify_backend(
    kind: str,
    api_key: str = "",
    local_base_url: str = "",
    local_model: str = "",
    nido_ai_proxy_url: str = "",
    nido_anon_key: str = "",
    http_getter: Callable[[str, dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
) -> dict[str, Any]:
    """Perform a lightweight, zero-token live check before declaring a backend ready."""
    getter = http_getter or _http_json
    k = kind.strip().lower()

    if k == "nido":
        token = api_key.strip()
        if not token:
            return {
                "ok": False,
                "kind": "nido",
                "models": [],
                "selectedModel": "",
                "visionReady": False,
                "message": "Chưa đăng nhập Tài khoản Nido.",
            }
        proxy_url = (
            nido_ai_proxy_url.strip()
            or "https://educenter-ai-proxy.ttd1232004.workers.dev/functions/v1/ai-proxy"
        ).rstrip("/")
        hdrs: dict[str, str] = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        if nido_anon_key.strip():
            hdrs["apikey"] = nido_anon_key.strip()
        st_n, data_n, err_n = getter(f"{proxy_url}/quota", hdrs, 5.0)
        if st_n == 200 and isinstance(data_n, dict):
            snap = data_n.get("quotaSnapshot") if isinstance(data_n.get("quotaSnapshot"), dict) else {}
            is_pro = bool(data_n.get("isCompanionPro") if "isCompanionPro" in data_n else data_n.get("isPro", False))
            rem = int(snap.get("aiCreditsRemaining") or 0)
            tot = int(snap.get("aiCreditsQuota") or 0)
            if is_pro and rem > 0:
                return {
                    "ok": True,
                    "kind": "nido",
                    "models": ["nido-llama", "gemini-2.5-flash"],
                    "selectedModel": "nido-llama",
                    "visionReady": False,
                    "message": f"Tài khoản Nido sẵn sàng (còn {rem}/{tot} lượt AI · hỗ trợ NidoOffice & NidoAgent).",
                }
            return {
                "ok": True,
                "kind": "nido",
                "models": ["nido-llama"],
                "selectedModel": "nido-llama",
                "visionReady": False,
                "message": "Đã kết nối Tài khoản Nido (gói Miễn phí — nâng cấp Gói Đồng Hành để bật AI Credits).",
            }
        if st_n in (401, 403):
            return {
                "ok": False,
                "kind": "nido",
                "models": [],
                "selectedModel": "",
                "visionReady": False,
                "message": f"Phiên Tài khoản Nido đã hết hạn hoặc không hợp lệ (HTTP {st_n}).",
            }
        return {
            "ok": False,
            "kind": "nido",
            "models": [],
            "selectedModel": "",
            "visionReady": False,
            "message": f"Chưa kiểm tra được Tài khoản Nido (HTTP {st_n}): {err_n[:100]}",
        }

    if k == "local":
        base = (local_base_url.strip() or OLLAMA_DEFAULT_BASE_URL).rstrip("/")
        models: list[str] = []
        # Try /api/tags first when pointing to Ollama /v1
        if base.endswith("/v1"):
            tags_url = base[:-3] + "/api/tags"
            st_t, data_t, _ = getter(tags_url, None, 2.0)
            if st_t == 200 and isinstance(data_t, dict):
                models = [
                    str(m["name"]).strip()
                    for m in data_t.get("models", [])
                    if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip()
                ]
        if not models:
            st_m, data_m, err_m = getter(f"{base}/models", None, 2.0)
            if st_m != 200:
                return {
                    "ok": False,
                    "kind": "local",
                    "models": [],
                    "selectedModel": "",
                    "visionReady": False,
                    "message": f"Không kết nối được máy chủ AI cục bộ ({base}). Hãy bật Ollama trước.",
                }
            if isinstance(data_m, dict):
                models = [
                    str(m["id"]).strip()
                    for m in data_m.get("data", [])
                    if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"].strip()
                ]
        if not models:
            return {
                "ok": False,
                "kind": "local",
                "models": [],
                "selectedModel": "",
                "visionReady": False,
                "message": "Ollama đã chạy nhưng chưa tải model nào (0 model). Hãy bấm tải model bên dưới.",
            }
        wanted = local_model.strip()
        if wanted and wanted in models:
            selected = wanted
        elif wanted and any(m.startswith(wanted) for m in models):
            selected = next(m for m in models if m.startswith(wanted))
        else:
            # Prefer a vision-capable model if available, else first installed model
            selected = next((m for m in models if is_vision_model(m)), models[0])
        vision_ok = is_vision_model(selected) or any(is_vision_model(m) for m in models)
        vision_note = "hỗ trợ Vision OCR" if vision_ok else "chỉ xử lý văn bản (chưa có model Vision)"
        return {
            "ok": True,
            "kind": "local",
            "models": models,
            "selectedModel": selected,
            "visionReady": vision_ok,
            "message": f"AI cục bộ sẵn sàng ({len(models)} model · đang chọn {selected} · {vision_note}).",
        }

    key = api_key.strip()
    if not key:
        return {
            "ok": False,
            "kind": k,
            "models": [],
            "selectedModel": "",
            "visionReady": False,
            "message": f"Chưa nhập khóa API cho {k}.",
        }

    if k == "gemini":
        st, _, err = getter(
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
            {"x-goog-api-key": key},
            4.5,
        )
        default_m = "gemini-2.5-flash"
    elif k == "openai":
        st, _, err = getter(
            "https://api.openai.com/v1/models",
            {"Authorization": f"Bearer {key}"},
            4.5,
        )
        default_m = "gpt-4o-mini"
    elif k == "anthropic":
        st, _, err = getter(
            "https://api.anthropic.com/v1/models",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            4.5,
        )
        default_m = "claude-sonnet-4-20250514"
    else:
        return {
            "ok": False,
            "kind": k,
            "models": [],
            "selectedModel": "",
            "visionReady": False,
            "message": f"Nhà cung cấp không hỗ trợ: {k}",
        }

    if st == 200:
        return {
            "ok": True,
            "kind": k,
            "models": [default_m],
            "selectedModel": default_m,
            "visionReady": True,
            "message": f"Xác thực {k.upper()} thành công (sẵn sàng Text + Vision OCR · mặc định {default_m}).",
        }
    if st in (401, 403) or (st == 400 and "API_KEY_INVALID" in err):
        return {
            "ok": False,
            "kind": k,
            "models": [],
            "selectedModel": "",
            "visionReady": False,
            "message": f"Khóa API {k.upper()} không hợp lệ hoặc bị thu hồi (HTTP {st}).",
        }
    if st == 429:
        return {
            "ok": True,
            "kind": k,
            "models": [default_m],
            "selectedModel": default_m,
            "visionReady": True,
            "message": f"Khóa {k.upper()} hợp lệ nhưng đang chạm giới hạn tốc độ/quota (HTTP 429).",
        }
    return {
        "ok": False,
        "kind": k,
        "models": [],
        "selectedModel": "",
        "visionReady": False,
        "message": f"Chưa kiểm tra được trực tuyến {k.upper()} (lỗi mạng hoặc HTTP {st}): {err[:100]}",
    }


_AGENT_FRIENDLY_LABELS: dict[str, str] = {
    "agy": "Google / Gemini",
    "codex": "ChatGPT",
    "claude": "Claude",
}


def format_agent_names(agent_states: list[dict[str, Any]]) -> list[str]:
    """Return human-readable provider names for signed-in CLI agents."""
    names: list[str] = []
    for entry in agent_states or []:
        if not isinstance(entry, dict) or not entry.get("signedIn"):
            continue
        pid = str(entry.get("id") or "").strip().lower()
        if not pid:
            continue
        label = _AGENT_FRIENDLY_LABELS.get(pid, pid.upper())
        if label not in names:
            names.append(label)
    return names


def _short_summary(text: str, limit: int = 32) -> str:
    s = (text or "").strip()
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def compute_capability_matrix(
    gateway_health: dict[str, Any] | None,
    local_info: dict[str, Any],
    agent_states: list[dict[str, Any]],
    nido_account: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute exact 3-pillar readiness (NidoBox OCR, NidoOffice AI, NidoAgent)."""
    pb = (gateway_health or {}).get("primaryBackend", {}) if isinstance(gateway_health, dict) else {}
    gw_kind = str(pb.get("kind") or "gemini")
    gw_configured = bool(pb.get("configured", False))
    gw_reachable = bool(pb.get("reachable", False))
    gw_model = str(pb.get("defaultModel") or "")

    nido_acct = nido_account if isinstance(nido_account, dict) else {}
    nido_signed_in = bool(nido_acct.get("signedIn"))
    nido_pro = bool(nido_acct.get("isPro"))
    nido_quota = nido_acct.get("quota") if isinstance(nido_acct.get("quota"), dict) else {}
    nido_remaining = int(nido_quota.get("aiCreditsRemaining") or 0) if nido_quota else 0
    nido_total = int(nido_quota.get("aiCreditsQuota") or 0) if nido_quota else 0
    nido_ai_ready = bool(nido_signed_in and nido_pro and (nido_remaining > 0 or not nido_quota))

    backends_map = (gateway_health or {}).get("backends") if isinstance(gateway_health, dict) else None
    if not isinstance(backends_map, dict):
        backends_map = {}

    secondary_vision_kind = ""
    secondary_vision_model = ""
    for vk in ("gemini", "openai", "anthropic"):
        b_info = backends_map.get(vk)
        if isinstance(b_info, dict) and b_info.get("configured") and b_info.get("reachable", True):
            secondary_vision_kind = vk
            secondary_vision_model = str(b_info.get("defaultModel") or "")
            break
    if not secondary_vision_kind:
        lb_info = backends_map.get("local")
        if isinstance(lb_info, dict) and lb_info.get("configured") and lb_info.get("reachable") and bool(local_info.get("hasVisionLocalModel")):
            secondary_vision_kind = "local"
            secondary_vision_model = str(lb_info.get("defaultModel") or "")

    if gw_kind == "local":
        has_local_models = bool(local_info.get("hasReadyLocalModel"))
        gw_ready = gw_configured and gw_reachable and has_local_models
        vision_ready = (gw_ready and (is_vision_model(gw_model) or bool(local_info.get("hasVisionLocalModel")))) or bool(secondary_vision_kind)
    elif gw_kind == "nido":
        # Respect server-confirmed Nido Pro quota when nido_account metadata is available
        gw_ready = gw_configured and gw_reachable and (nido_ai_ready if nido_signed_in else True)
        vision_ready = bool(secondary_vision_kind)
    else:
        gw_ready = gw_configured and gw_reachable
        vision_ready = (gw_ready and gw_kind in ("gemini", "openai", "anthropic")) or bool(secondary_vision_kind)

    signed_agents = [a for a in agent_states if a.get("signedIn")]
    installed_agents = [a for a in agent_states if a.get("installed")]
    friendly_agents = format_agent_names(agent_states)
    office_agent_names = ", ".join(friendly_agents)

    # 1. NidoBox OCR & Vision
    if vision_ready:
        eff_kind = gw_kind if (gw_kind in ("gemini", "openai", "anthropic") or (gw_kind == "local" and not secondary_vision_kind)) else secondary_vision_kind
        eff_model = gw_model if eff_kind == gw_kind else secondary_vision_model
        eff_label = "Ollama" if eff_kind == "local" else eff_kind.upper()
        ocr_summary = _short_summary(f"{eff_label} · {eff_model}" if eff_model else eff_label, 28)
        ocr_detail = (
            f"Sẵn sàng qua {eff_label} ({eff_model or 'auto'}) — nhận diện ảnh giữ bảng, dịch Anh–Việt và xuất NidoOffice."
        )
    elif gw_ready and gw_kind == "local":
        ocr_summary = "Cần mô hình hỗ trợ ảnh"
        ocr_detail = (
            "Đang tắt — Ollama hiện chỉ có mô hình văn bản. Tải thêm gemma3:4b hoặc qwen2.5vl:7b trong mục Nâng cao để bật."
        )
    elif gw_kind == "nido" and (nido_ai_ready or gw_ready):
        ocr_summary = "Cần thêm Gemini hoặc Ollama ảnh"
        ocr_detail = (
            "Dịch Anh–Việt và xuất NidoOffice đã sẵn sàng qua Tài khoản Nido; thêm khóa Gemini miễn phí hoặc Ollama hỗ trợ ảnh để nhận diện chữ."
        )
    elif gw_kind == "local" and local_info.get("ollama", {}).get("running") and not local_info.get("hasReadyLocalModel"):
        ocr_summary = "Chưa tải mô hình ảnh"
        ocr_detail = "Đang tắt — Ollama đang chạy nhưng chưa có mô hình nào. Hãy tải gemma3:4b trong mục Nâng cao."
    else:
        ocr_summary = "Chưa bật nhận diện ảnh"
        ocr_detail = "Đang tắt — cần thêm khóa API ở mục Nâng cao hoặc tải mô hình hỗ trợ ảnh Ollama."

    # 2. NidoOffice AI (supports Nido Account, NidoAI Gateway, and native Agent CLIs)
    office_ready = gw_ready or nido_ai_ready or bool(signed_agents)
    if gw_ready and gw_kind == "nido":
        acct_email = str(nido_acct.get("email") or "").strip()
        credits_part = f" · còn {nido_remaining}/{nido_total} lượt" if nido_total > 0 else ""
        office_summary = "Tài khoản Nido"
        office_detail = (
            f"Ưu tiên Tài khoản Nido ({acct_email or 'Pro'}{credits_part})"
            + (f" · song song {office_agent_names}." if friendly_agents else ".")
        )
    elif gw_ready:
        gw_label = "Ollama" if gw_kind == "local" else gw_kind.upper()
        office_summary = _short_summary(f"{gw_label} · {gw_model}" if gw_model else gw_label, 28)
        office_detail = f"Ưu tiên {gw_label} ({gw_model or 'auto'})" + (
            f" · song song {office_agent_names}." if friendly_agents else "."
        )
    elif nido_ai_ready:
        credits_part = f" (còn {nido_remaining}/{nido_total} lượt)" if nido_total > 0 else ""
        office_summary = "Tài khoản Nido"
        office_detail = f"Sẵn sàng qua Tài khoản Nido {nido_acct.get('planName', 'Pro')}{credits_part}."
    elif friendly_agents:
        office_summary = _short_summary(friendly_agents[0], 28)
        office_detail = (
            f"Sẵn sàng qua tài khoản {office_agent_names} — chọn trực tiếp trong NidoOffice."
        )
    elif nido_signed_in and not nido_pro:
        office_summary = "Cần nâng cấp hoặc kết nối AI"
        office_detail = (
            "Đã đăng nhập Tài khoản Nido (Miễn phí) — nâng cấp Gói Đồng Hành hoặc thêm tài khoản/khóa AI."
        )
    elif gw_kind == "local" and local_info.get("ollama", {}).get("running") and not local_info.get("hasReadyLocalModel"):
        office_summary = "Chưa tải mô hình Ollama"
        office_detail = "Chưa sẵn sàng — Ollama có 0 mô hình. Bấm tải mô hình cục bộ ở mục Nâng cao."
    else:
        office_summary = "Chưa kết nối tài khoản"
        office_detail = "Chưa bật — NidoOffice soạn thảo và ký số vẫn dùng bình thường; đăng nhập Tài khoản Nido hoặc Google / Gemini khi cần trợ lý AI."

    # 3. NidoAgent & Coding Agents
    agent_ready = bool(signed_agents) or gw_ready or nido_ai_ready
    if nido_ai_ready or (gw_ready and gw_kind == "nido"):
        extra = f" · song song {office_agent_names}" if friendly_agents else ""
        credits_part = f" · còn {nido_remaining} lượt" if nido_total > 0 else ""
        agent_summary = "Tài khoản Nido"
        agent_detail = f"Ưu tiên Tài khoản Nido ({nido_acct.get('email') or 'Pro'}{credits_part}){extra}."
    elif friendly_agents:
        gw_label = f"Ollama ({gw_model or 'local'})" if gw_kind == "local" else gw_kind.upper()
        agent_summary = _short_summary(friendly_agents[0], 28)
        agent_detail = f"Ưu tiên tài khoản {office_agent_names}" + (
            f" · kèm {gw_label} ngoại tuyến." if (gw_ready and gw_kind == "local") else (f" · kèm {gw_label}." if gw_ready else ".")
        )
    elif gw_ready:
        gw_label = f"Ollama ({gw_model or 'local'})" if gw_kind == "local" else gw_kind.upper()
        agent_summary = _short_summary(f"Ollama · {gw_model}" if gw_kind == "local" and gw_model else ("Ollama" if gw_kind == "local" else gw_kind.upper()), 28)
        agent_detail = f"Sẵn sàng qua {gw_label}. Có thể đăng nhập thêm Tài khoản Nido hoặc Google / Gemini, ChatGPT, Claude."
    elif nido_signed_in and not nido_pro:
        agent_summary = "Cần nâng cấp hoặc kết nối AI"
        agent_detail = "Đã đăng nhập Tài khoản Nido (Miễn phí) — nâng cấp Gói Đồng Hành hoặc đăng nhập thêm Google / Gemini, ChatGPT, Claude."
    elif installed_agents:
        inst_names = ", ".join(_AGENT_FRIENDLY_LABELS.get(str(a.get("id", "")).lower(), str(a.get("id", ""))) for a in installed_agents)
        agent_summary = "Chờ đăng nhập tài khoản"
        agent_detail = f"Đã cài công cụ ({inst_names}) nhưng chưa đăng nhập trình duyệt."
    else:
        agent_summary = "Chưa kết nối tài khoản"
        agent_detail = "Chưa thiết lập — Đăng nhập Tài khoản Nido, Google / Gemini, hoặc nhập khóa Gemini miễn phí."

    return {
        "nidobox_ocr": {
            "title": "Nhận diện ảnh",
            "ready": vision_ready,
            "badge": "Sẵn sàng" if vision_ready else "Đang tắt",
            "summary": ocr_summary,
            "detail": ocr_detail,
        },
        "nidooffice_ai": {
            "title": "NidoOffice",
            "ready": office_ready,
            "badge": "Sẵn sàng" if office_ready else "Chưa bật",
            "summary": office_summary,
            "detail": office_detail,
        },
        "nidoagent": {
            "title": "NidoAgent",
            "ready": agent_ready,
            "badge": "Sẵn sàng" if agent_ready else "Chưa bật",
            "summary": agent_summary,
            "detail": agent_detail,
        },
    }


def build_ai_readiness_report(
    hw: HardwareProfile,
    local_info: dict[str, Any],
    gateway_health: dict[str, Any] | None,
    agent_states: list[dict[str, Any]],
    nido_account: dict[str, Any] | None = None,
) -> dict[str, Any]:
    caps = compute_capability_matrix(gateway_health, local_info, agent_states, nido_account=nido_account)
    rec_models = recommend_local_models(hw)

    gpu_part = (
        f"GPU {hw.gpu_name}" + (f" ({hw.gpu_vram_gb:.1f} GB VRAM)" if hw.gpu_vram_gb > 0 else "")
        if hw.gpu_name
        else "không có GPU rời"
    )
    if hw.tier == "cloud-first":
        rec_vi = (
            "Khuyến nghị #1: Đăng nhập Tài khoản Nido (dùng chung cho NidoOffice, NidoAgent và đồng bộ cài đặt) "
            "hoặc Google Antigravity / ChatGPT / Claude."
        )
    elif hw.tier == "hybrid":
        rec_vi = (
            "Máy chạy tốt cả AI đám mây (Tài khoản Nido / Google Gemini) lẫn AI cục bộ Ollama (gemma3:4b hỗ trợ cả Vision OCR)."
        )
    else:
        rec_vi = (
            "Phần cứng mạnh — chạy mượt AI cục bộ ngoại tuyến qua Ollama (gemma3:12b, qwen2.5vl:7b) hoặc kết hợp Tài khoản Nido."
        )

    ol = local_info.get("ollama", {})
    loaded_models = [str(m) for m in (ol.get("loadedModels") or []) if m]
    loaded_ram_mib = int(ol.get("loadedRamMib") or 0)
    if ol.get("state") == "ready":
        n_mod = len(ol.get("models", []))
        if loaded_models:
            ram_part = f" (~{loaded_ram_mib / 1024.0:.1f} GB)" if loaded_ram_mib >= 100 else ""
            ol_txt = f"Đang nạp trong RAM: {', '.join(loaded_models[:2])}{ram_part} · Đã tải {n_mod} mô hình"
        else:
            ol_txt = f"Sẵn sàng (0 mô hình trong RAM) · Đã tải {n_mod} mô hình: {', '.join(ol.get('models', [])[:3])}"
    elif ol.get("state") == "installed-no-models":
        ol_txt = "Ollama đang chạy nhưng chưa tải mô hình nào"
    elif ol.get("state") == "installed-not-running":
        ol_txt = "Đã cài Ollama (đang dừng, không tốn RAM)"
    else:
        ol_txt = "Chưa cài Ollama"

    return {
        "hardware": asdict(hw),
        "hardwareLineVi": (
            f"{hw.ram_gb:.1f} GB RAM · {hw.cpu_cores} CPU · {gpu_part} · {hw.free_disk_gb:.1f} GB trống ({hw.arch})"
        ),
        "recommendationVi": rec_vi,
        "ollamaStatusVi": ol_txt,
        "local": local_info,
        "capabilities": caps,
        "recommendedModels": [asdict(m) for m in rec_models],
        "nidoAccount": nido_account or {"signedIn": False},
        "anyAiReady": any(c["ready"] for c in caps.values()),
    }


def describe_ai_routing_state(
    primary_backend: str,
    local_model: str,
    local_info: dict[str, Any],
    agent_states: list[dict[str, Any]],
    nido_account: dict[str, Any] | None = None,
    env_keys: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Summarize active AI priority mode and quick switch options in plain Vietnamese."""
    p_kind = (primary_backend or "gemini").strip().lower()
    env_map = env_keys if isinstance(env_keys, dict) else {}
    nido_acct = nido_account if isinstance(nido_account, dict) else {}
    nido_pro = bool(nido_acct.get("signedIn") and nido_acct.get("isPro"))
    signed_agents = format_agent_names(agent_states)
    installed_local = [str(m) for m in (local_info.get("installedModels") or []) if m]
    vision_local = [str(m) for m in (local_info.get("visionModels") or []) if m]
    clean_local_model = (local_model or "").strip()
    suggested_local = ""
    if clean_local_model and any(
        m == clean_local_model or m.startswith(f"{clean_local_model}:") for m in installed_local
    ):
        suggested_local = clean_local_model
    elif vision_local:
        suggested_local = vision_local[0]
    elif installed_local:
        suggested_local = installed_local[0]

    # Determine the best non-local account / cloud fallback label
    if nido_pro:
        cloud_label = "Tài khoản Nido"
    elif signed_agents:
        cloud_label = f"tài khoản {', '.join(signed_agents)}"
    elif (env_map.get("GEMINI_API_KEY") or "").strip():
        cloud_label = "Google Gemini"
    elif (env_map.get("OPENAI_API_KEY") or "").strip():
        cloud_label = "OpenAI"
    elif (env_map.get("ANTHROPIC_API_KEY") or "").strip():
        cloud_label = "Anthropic Claude"
    else:
        cloud_label = ""

    if p_kind == "local" and (installed_local or clean_local_model):
        active_m = clean_local_model or suggested_local or "Ollama"
        if signed_agents:
            subtitle = (
                f"Đang ưu tiên Ollama ({active_m}); "
                f"tài khoản {', '.join(signed_agents)} vẫn sẵn sàng song song."
            )
            primary_agent = signed_agents[0]
            action_label = f"Về {primary_agent}" if len(signed_agents) == 1 and len(primary_agent) <= 16 else "Về tài khoản AI"
        elif cloud_label:
            subtitle = f"Đang ưu tiên Ollama ({active_m}) chạy ngoại tuyến trên máy."
            action_label = f"Về {cloud_label}" if len(cloud_label) <= 18 else "Về AI đám mây"
        else:
            subtitle = f"Đang dùng Ollama ({active_m}) chạy ngoại tuyến trên máy."
            action_label = "Ngưng Ollama"
        return {
            "mode": "local",
            "subtitle": subtitle,
            "actionKind": "deactivate_local",
            "actionLabel": action_label,
            "suggestedLocalModel": active_m,
            "cloudLabel": cloud_label,
        }

    # Non-local mode (Nido / API key / CLI-only AGY)
    active_cloud = ""
    if p_kind == "nido" and nido_pro:
        active_cloud = "Tài khoản Nido"
    elif p_kind == "gemini" and (env_map.get("GEMINI_API_KEY") or "").strip():
        active_cloud = "Google Gemini"
    elif p_kind == "openai" and (env_map.get("OPENAI_API_KEY") or "").strip():
        active_cloud = "OpenAI"
    elif p_kind == "anthropic" and (env_map.get("ANTHROPIC_API_KEY") or "").strip():
        active_cloud = "Anthropic Claude"
    elif cloud_label:
        active_cloud = cloud_label

    if active_cloud and suggested_local:
        subtitle = f"Đang ưu tiên {active_cloud}; Ollama ({suggested_local}) ở chế độ chờ."
        return {
            "mode": "cloud" if (p_kind != "local" and (nido_pro or any(env_map.get(k) for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")))) else "cli-only",
            "subtitle": subtitle,
            "actionKind": "activate_local",
            "actionLabel": "Bật Ollama",
            "suggestedLocalModel": suggested_local,
            "cloudLabel": active_cloud,
        }
    if active_cloud:
        return {
            "mode": "cloud" if (nido_pro or any(env_map.get(k) for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"))) else "cli-only",
            "subtitle": f"Đang ưu tiên {active_cloud}.",
            "actionKind": "none",
            "actionLabel": "",
            "suggestedLocalModel": "",
            "cloudLabel": active_cloud,
        }
    if suggested_local:
        return {
            "mode": "unconfigured",
            "subtitle": f"Chưa bật nguồn chính; sẵn sàng kích hoạt Ollama ({suggested_local}).",
            "actionKind": "activate_local",
            "actionLabel": "Bật Ollama",
            "suggestedLocalModel": suggested_local,
            "cloudLabel": "",
        }
    return {
        "mode": "unconfigured",
        "subtitle": "Chưa chọn nguồn AI chính — đăng nhập tài khoản hoặc tải mô hình Ollama.",
        "actionKind": "none",
        "actionLabel": "",
        "suggestedLocalModel": "",
        "cloudLabel": "",
    }


def parse_ollama_sha256sum(sha_text: str, asset_name: str) -> str | None:
    for line in sha_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            digest = parts[0].strip().lower()
            fname = parts[-1].lstrip("*./").strip()
            if fname == asset_name and re.fullmatch(r"[0-9a-f]{64}", digest):
                return digest
    return None


def is_ollama_endpoint_active(
    http_getter: Callable[[str, dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
    system_active_probe: Callable[[], bool] | None = None,
) -> bool:
    """Return True if an Ollama daemon (e.g. system ollama.service) is already serving 127.0.0.1:11434."""
    getter = http_getter or _http_json
    try:
        st, data, _ = getter("http://127.0.0.1:11434/api/tags", None, 0.5)
        if st == 200 and isinstance(data, dict):
            return True
    except Exception:
        pass
    if system_active_probe is not None:
        try:
            return bool(system_active_probe())
        except Exception:
            return False
    if shutil.which("systemctl"):
        try:
            res = subprocess.run(
                ["systemctl", "is-active", "--quiet", "ollama.service"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
            if res.returncode == 0:
                return True
        except Exception:
            pass
    return False


def ensure_ollama_running(
    home_dir: Path,
    ollama_bin: str,
    http_getter: Callable[[str, dict[str, str] | None, float], tuple[int, Any, str]] | None = None,
    system_active_probe: Callable[[], bool] | None = None,
    reload_systemd: bool = True,
) -> str:
    """Reuse an already-running Ollama daemon on 11434; otherwise enable the user service.

    Prevents creating a competing `~/.config/systemd/user/ollama.service` that would
    collide with a system-installed `/etc/systemd/system/ollama.service` on port 11434.
    """
    if is_ollama_endpoint_active(
        http_getter=http_getter, system_active_probe=system_active_probe
    ):
        return "external-running"
    _ensure_ollama_user_service(home_dir, ollama_bin, reload_systemd=reload_systemd)
    return "user-service"


def list_custom_ollama_models(
    installed_models: list[str],
    recommended_ids: list[str],
) -> list[dict[str, Any]]:
    """Return user-pulled Ollama models that are not already covered by curated recommendations."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for raw in installed_models:
        mid = str(raw or "").strip()
        if not mid or mid in seen:
            continue
        if any(mid == rid or mid.startswith(f"{rid}:") for rid in recommended_ids):
            continue
        seen.add(mid)
        out.append(
            {
                "id": mid,
                "supports_vision": is_vision_model(mid),
            }
        )
    return out


def install_ollama_user(
    home_dir: Path | None = None,
    on_progress: ProgressCallback | None = None,
    arch: str | None = None,
) -> tuple[bool, str, str | None]:
    """Install official Ollama release into ~/.local/share/nido/ollama with SHA256 verification (zero root)."""
    home = home_dir or Path.home()
    existing = resolve_ollama_binary(home)
    if existing:
        ensure_ollama_running(home, existing)
        return True, f"Ollama đã có sẵn tại {existing}.", existing

    target_arch = normalize_linux_arch(arch)
    if target_arch not in ("amd64", "arm64"):
        return False, f"Kiến trúc chưa hỗ trợ cài Ollama tự động: {target_arch}", None

    if on_progress:
        on_progress(5, "Đang kiểm tra phiên bản Ollama chính chủ mới nhất trên GitHub...")

    st, rel_data, err = _http_json(OLLAMA_RELEASES_API, None, 12.0)
    if st != 200 or not isinstance(rel_data, dict):
        return False, f"Không truy vấn được bản phát hành Ollama: {err[:160]}", None

    assets = rel_data.get("assets", [])
    wanted_names = (f"ollama-linux-{target_arch}.tar.zst", f"ollama-linux-{target_arch}.tgz")
    asset_url = ""
    asset_name = ""
    sha_url = ""
    for a in assets:
        if not isinstance(a, dict):
            continue
        nm = str(a.get("name", ""))
        if nm == "sha256sum.txt":
            sha_url = str(a.get("browser_download_url", ""))
        if not asset_url and nm in wanted_names:
            asset_name = nm
            asset_url = str(a.get("browser_download_url", ""))

    if not asset_url or not sha_url:
        return False, f"Không tìm thấy gói Ollama ({target_arch}) hoặc sha256sum.txt trên GitHub Releases.", None

    if asset_name.endswith(".tar.zst") and not shutil.which("zstd"):
        return (
            False,
            "Cần công cụ giải nén `zstd` để cài Ollama (.tar.zst). Hãy cài gói `zstd` trước.",
            None,
        )

    if on_progress:
        on_progress(12, f"Đang tải bảng kiểm SHA256 cho {asset_name}...")
    try:
        with urllib.request.urlopen(
            urllib.request.Request(sha_url, headers={"User-Agent": "NidoHub-AI/1.0"}), timeout=15.0
        ) as r_sha:
            sha_text = r_sha.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return False, f"Không tải được sha256sum.txt của Ollama: {exc}", None

    expected_sha = parse_ollama_sha256sum(sha_text, asset_name)
    if not expected_sha:
        return False, f"Không tìm thấy mã SHA256 cho {asset_name} trong sha256sum.txt.", None

    install_dir = home / ".local" / "share" / "nido" / "ollama"
    install_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nido-ollama-") as td:
        arc_path = Path(td) / asset_name
        hasher = hashlib.sha256()
        if on_progress:
            on_progress(18, f"Đang tải {asset_name} từ Ollama chính chủ...")
        try:
            with urllib.request.urlopen(
                urllib.request.Request(asset_url, headers={"User-Agent": "NidoHub-AI/1.0"}),
                timeout=300.0,
            ) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                with arc_path.open("wb") as fh:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        done += len(chunk)
                        if on_progress and total > 0:
                            pct = 18 + int((done / total) * 62)
                            on_progress(
                                min(80, pct),
                                f"Đang tải Ollama ({done // (1024*1024)}/{total // (1024*1024)} MB)...",
                            )
        except Exception as exc:
            return False, f"Lỗi tải gói Ollama: {exc}", None

        actual_sha = hasher.hexdigest().lower()
        if actual_sha != expected_sha:
            return (
                False,
                f"Xác thực SHA256 Ollama thất bại (kỳ vọng {expected_sha[:12]}..., thực tế {actual_sha[:12]}...).",
                None,
            )

        if on_progress:
            on_progress(85, "Xác thực SHA256 thành công. Đang giải nén vào thư mục người dùng...")
        tar_cmd = ["tar", "--zstd", "-xf", str(arc_path), "-C", str(install_dir)] if asset_name.endswith(".zst") else [
            "tar",
            "-xzf",
            str(arc_path),
            "-C",
            str(install_dir),
        ]
        res_tar = subprocess.run(tar_cmd, capture_output=True, text=True, check=False)
        if res_tar.returncode != 0:
            return False, f"Lỗi giải nén Ollama: {(res_tar.stderr or res_tar.stdout).strip()[:200]}", None

    ol_bin = install_dir / "bin" / "ollama"
    if not ol_bin.is_file():
        return False, f"Không tìm thấy tệp thực thi ollama sau khi giải nén tại {ol_bin}.", None
    os.chmod(ol_bin, 0o755)

    local_bin = home / ".local" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    link_path = local_bin / "ollama"
    try:
        if link_path.is_symlink() or link_path.exists():
            link_path.unlink()
        link_path.symlink_to(ol_bin)
    except OSError:
        pass

    if on_progress:
        on_progress(95, "Đang bật dịch vụ Ollama cục bộ (127.0.0.1:11434)...")
    ensure_ollama_running(home, str(ol_bin))
    if on_progress:
        on_progress(100, "Đã cài đặt & khởi chạy Ollama thành công!")
    return True, f"Đã cài đặt Ollama chính chủ (SHA256 hợp lệ) tại {ol_bin}.", str(ol_bin)


def compute_ollama_memory_limits(ram_gb: float) -> tuple[int, int]:
    """Return dynamic cgroup v2 (MemoryHigh MiB, MemoryMax MiB) scaled to host RAM.

    Targets ~50% RAM soft ceiling (MemoryHigh) and ~65% RAM hard ceiling (MemoryMax)
    while always reserving >=2 GiB (<12 GiB hosts) or >=3 GiB (>=12 GiB hosts)
    so GNOME Shell, NidoOffice, and browsers remain responsive under local LLM load.
    """
    safe_ram_gb = max(2.0, float(ram_gb or 4.0))
    total_mib = max(2048, int(round(safe_ram_gb * 1024)))
    desktop_reserve_mib = 2048 if safe_ram_gb < 12.0 else 3072
    raw_max = min(int(round(total_mib * 0.65)), max(1536, total_mib - desktop_reserve_mib))
    max_mib = max(1536, (raw_max // 128) * 128)
    raw_high = min(int(round(total_mib * 0.50)), max(1024, max_mib - 512))
    high_mib = max(1024, (raw_high // 128) * 128)
    if high_mib >= max_mib:
        high_mib = max(1024, max_mib - 256)
    return high_mib, max_mib


def _ensure_ollama_user_service(
    home_dir: Path,
    ollama_bin: str,
    ram_gb: float | None = None,
    reload_systemd: bool = True,
    gpu_name: str | None = None,
    gpu_vram_gb: float | None = None,
) -> Path:
    unit_dir = home_dir / ".config" / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit_file = unit_dir / "ollama.service"
    eff_ram_gb = _read_ram_gb() if ram_gb is None else ram_gb
    mem_high_mib, mem_max_mib = compute_ollama_memory_limits(eff_ram_gb)
    if gpu_name is None and gpu_vram_gb is None:
        eff_gpu_name, eff_gpu_vram_gb = _detect_gpu()
    else:
        eff_gpu_name = (gpu_name or "").strip()
        eff_gpu_vram_gb = float(gpu_vram_gb or 0.0)
    extra_env = ""
    # On VMs with virtual/software GPUs only, force CPU inference so Ollama skips
    # broken virtual Vulkan/OpenCL probing; bare-metal & GPU-passthrough stay auto.
    if eff_gpu_name and "(VM)" in eff_gpu_name and eff_gpu_vram_gb <= 0.0:
        extra_env = "Environment=OLLAMA_NUM_GPU=0\n"
    unit_file.write_text(
        "[Unit]\n"
        "Description=Ollama Local LLM Runtime (Ubuntu-Nido User Service)\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        "Environment=OLLAMA_HOST=127.0.0.1:11434\n"
        "Environment=OLLAMA_KEEP_ALIVE=3m\n"
        "Environment=OLLAMA_MAX_LOADED_MODELS=1\n"
        "Environment=OLLAMA_NUM_PARALLEL=1\n"
        "Environment=OLLAMA_FLASH_ATTENTION=1\n"
        f"{extra_env}"
        "NoNewPrivileges=yes\n"
        f"MemoryHigh={mem_high_mib}M\n"
        f"MemoryMax={mem_max_mib}M\n"
        "OOMScoreAdjust=500\n"
        f"ExecStart={ollama_bin} serve\n"
        "Restart=on-failure\n"
        "RestartSec=3\n\n"
        "[Install]\n"
        "WantedBy=default.target\n",
        encoding="utf-8",
    )
    if reload_systemd and shutil.which("systemctl"):
        subprocess.run(
            ["systemctl", "--user", "daemon-reload"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        subprocess.run(
            ["systemctl", "--user", "enable", "--now", "ollama.service"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
    return unit_file


def pull_ollama_model(
    model_name: str,
    home_dir: Path | None = None,
    on_progress: ProgressCallback | None = None,
    handle: Any = None,
) -> tuple[bool, str]:
    clean_model = model_name.strip()
    if not clean_model or not re.fullmatch(r"[a-zA-Z0-9._:/-]{2,96}", clean_model):
        return False, f"Tên model Ollama không hợp lệ: {model_name!r}"

    ol_bin = resolve_ollama_binary(home_dir)
    if not ol_bin:
        return False, "Chưa cài đặt Ollama trên máy. Hãy bấm 'Cài Ollama' trước."

    ensure_ollama_running(home_dir or Path.home(), ol_bin)

    if on_progress:
        on_progress(5, f"Đang tải model {clean_model} về máy (Ollama)...")
    env = os.environ.copy()
    env.setdefault("OLLAMA_HOST", "127.0.0.1:11434")
    proc = subprocess.Popen(
        [ol_bin, "pull", clean_model],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
        start_new_session=True,
    )
    if handle is not None:
        handle.attach(proc, use_pgid=True)
    assert proc.stdout is not None
    pct_re = re.compile(r"(\d{1,3})%")
    last_lines: deque[str] = deque(maxlen=50)
    for raw in proc.stdout:
        line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw).strip()
        if not line:
            continue
        last_lines.append(line)
        m = pct_re.search(line)
        pct = int(m.group(1)) if m else 35
        if on_progress:
            on_progress(min(98, max(5, pct)), f"{clean_model}: {line[:120]}")

    rc = proc.wait()
    if handle is not None and getattr(handle, "cancelled", False):
        return False, f"Đã hủy tải mô hình {clean_model}."
    if rc == 0:
        if on_progress:
            on_progress(100, f"Đã tải xong model {clean_model}!")
        return True, f"Đã tải thành công model cục bộ {clean_model}."
    tail = " | ".join(list(last_lines)[-2:]) if last_lines else f"mã lỗi {rc}"
    return False, f"Tải model {clean_model} thất bại: {tail[:200]}"
