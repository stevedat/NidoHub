#!/usr/bin/env python3
"""Generate deterministic PNG/SVG branding assets for NidoOS.

Uses Python standard library only (zlib + struct) so it runs cleanly on
macOS, Ubuntu chroot, and CI runners without Pillow or ImageMagick.
"""

from __future__ import annotations

import argparse
import math
import os
import struct
import zlib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = (
    ROOT_DIR
    / "iso-builder"
    / "config"
    / "includes.chroot"
    / "usr"
    / "share"
    / "backgrounds"
    / "ubuntu-nido"
)

NIDOOS_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <linearGradient id="nidoBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E293B" />
      <stop offset="100%" stop-color="#0B1120" />
    </linearGradient>
    <linearGradient id="nidoAmber" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24" />
      <stop offset="100%" stop-color="#EA580C" />
    </linearGradient>
    <linearGradient id="nidoEmerald" x1="0%" y1="100%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#059669" />
      <stop offset="100%" stop-color="#34D399" />
    </linearGradient>
  </defs>
  <rect x="12" y="12" width="232" height="232" rx="54" fill="url(#nidoBg)" stroke="#334155" stroke-width="4" />
  <rect x="64" y="64" width="28" height="128" rx="14" fill="url(#nidoEmerald)" />
  <rect x="164" y="64" width="28" height="128" rx="14" fill="#E2E8F0" />
  <path d="M78 78 L178 178" stroke="url(#nidoAmber)" stroke-width="30" stroke-linecap="round" />
  <circle cx="178" cy="78" r="11" fill="#FBBF24" />
</svg>
"""


NIDOOS_SYMBOLIC_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <rect x="2.2" y="2" width="2.4" height="12" rx="1.2" fill="#bebebe" />
  <rect x="11.4" y="2" width="2.4" height="12" rx="1.2" fill="#bebebe" />
  <path d="M3.4 3.2 L12.6 12.8" stroke="#bebebe" stroke-width="2.4" stroke-linecap="round" />
</svg>
"""

NIDOOS_APP_GRID_SYMBOLIC_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">
  <rect x="2" y="2" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="6.5" y="2" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="11" y="2" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="2" y="6.5" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="6.5" y="6.5" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="11" y="6.5" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="2" y="11" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="6.5" y="11" width="3" height="3" rx="1" fill="#bebebe" />
  <rect x="11" y="11" width="3" height="3" rx="1" fill="#bebebe" />
</svg>
"""

NIDOBOX_SYMBOLIC_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16" fill="none">
  <path d="M8 1.6 L13.8 4.8 V11.2 L8 14.4 L2.2 11.2 V4.8 Z" stroke="#bebebe" stroke-width="1.5" stroke-linejoin="round" />
  <path d="M2.4 5.0 L8 8.1 L13.6 5.0 M8 8.1 V14.2" stroke="#bebebe" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />
</svg>
"""

NIDOFLEET_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <linearGradient id="fleetBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E293B" />
      <stop offset="100%" stop-color="#0B1120" />
    </linearGradient>
    <linearGradient id="fleetTeal" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#2DD4BF" />
      <stop offset="100%" stop-color="#059669" />
    </linearGradient>
    <linearGradient id="fleetAmber" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24" />
      <stop offset="100%" stop-color="#EA580C" />
    </linearGradient>
  </defs>
  <rect x="12" y="12" width="232" height="232" rx="54" fill="url(#fleetBg)" stroke="#334155" stroke-width="4" />
  <path d="M128 48 L194 74 V124 C194 166 166 196 128 212 C90 196 62 166 62 124 V74 Z" fill="#0F172A" fill-opacity="0.88" stroke="url(#fleetTeal)" stroke-width="10" stroke-linejoin="round" />
  <line x1="128" y1="96" x2="94" y2="152" stroke="#34D399" stroke-width="10" stroke-linecap="round" />
  <line x1="128" y1="96" x2="162" y2="152" stroke="#E2E8F0" stroke-width="10" stroke-linecap="round" />
  <line x1="94" y1="152" x2="162" y2="152" stroke="#14B8A6" stroke-width="8" stroke-linecap="round" stroke-opacity="0.8" />
  <circle cx="128" cy="96" r="16" fill="url(#fleetAmber)" />
  <circle cx="94" cy="152" r="13" fill="#34D399" />
  <circle cx="162" cy="152" r="13" fill="#E2E8F0" />
</svg>
"""


def _nidoos_wordmark_svg(dark: bool) -> str:
    """Pure-geometry NidoOS crest + vector path wordmark (zero <text> tags for flutter_svg)."""
    fg = "#F8FAFC" if dark else "#0F172A"
    accent = "#10B981" if dark else "#0D9488"
    badge_stroke = "#334155" if dark else "#CBD5E1"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 120" width="360" height="120">
  <defs>
    <linearGradient id="wlBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E293B" />
      <stop offset="100%" stop-color="#0B1120" />
    </linearGradient>
    <linearGradient id="wlAmber" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24" />
      <stop offset="100%" stop-color="#EA580C" />
    </linearGradient>
    <linearGradient id="wlEmerald" x1="0%" y1="100%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#059669" />
      <stop offset="100%" stop-color="#34D399" />
    </linearGradient>
  </defs>
  <g transform="translate(8 10) scale(0.39)">
    <rect x="12" y="12" width="232" height="232" rx="54" fill="url(#wlBg)" stroke="{badge_stroke}" stroke-width="5" />
    <rect x="64" y="64" width="28" height="128" rx="14" fill="url(#wlEmerald)" />
    <rect x="164" y="64" width="28" height="128" rx="14" fill="#E2E8F0" />
    <path d="M78 78 L178 178" stroke="url(#wlAmber)" stroke-width="30" stroke-linecap="round" />
    <circle cx="178" cy="78" r="11" fill="#FBBF24" />
  </g>
  <!-- Pure vector geometric wordmark: NidoOS -->
  <g fill="none" stroke="{fg}" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round">
    <!-- N -->
    <path d="M128 82 V38 L156 82 V38" />
    <!-- i -->
    <path d="M174 52 V82" />
    <!-- d -->
    <path d="M214 38 V82" />
    <circle cx="201" cy="67" r="13.5" />
    <!-- o -->
    <circle cx="238" cy="67" r="13.5" />
  </g>
  <circle cx="174" cy="40" r="4.2" fill="{accent}" />
  <g fill="none" stroke="{accent}" stroke-width="6.8" stroke-linecap="round" stroke-linejoin="round">
    <!-- O -->
    <circle cx="282" cy="60" r="21" />
    <!-- S -->
    <path d="M342 46 C339 40 331 38 323 39 C315 40 311 45 312 51 C313 57 320 59 329 61 C338 63 344 66 344 73 C344 80 336 83 326 83 C317 83 311 79 309 74" />
  </g>
</svg>
"""


NIDOOS_STORAGE_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <rect x="4" y="4" width="56" height="56" rx="14" fill="#0F172A" stroke="#10B981" stroke-width="2.5" />
  <rect x="17" y="17" width="7" height="30" rx="3.5" fill="#10B981" />
  <rect x="40" y="17" width="7" height="30" rx="3.5" fill="#E2E8F0" />
  <path d="M20.5 20.5 L43.5 43.5" stroke="#F59E0B" stroke-width="7.5" stroke-linecap="round" />
</svg>
"""


INSTALLER_SLIDES = [
    (
        "Chào mừng đến với NidoOS",
        "Hệ điều hành tối giản, hiện đại trên nền tảng Ubuntu LTS 26.04.",
        "Giao diện GNOME tinh gọn với thanh Dock nổi ở đáy, bảng màu Xanh ngọc – Tối dịu mắt và tối ưu sẵn cho người dùng Việt Nam.",
        "Welcome to NidoOS",
        "A clean, modern AI-native desktop built on Ubuntu 26.04 LTS.",
        "Thoughtfully arranged GNOME layout with floating dock, emerald accents, and zero preinstalled bloat.",
    ),
    (
        "Tiếng Việt & 8 ngôn ngữ sẵn sàng ngay từ lần mở máy",
        "Bàn phím SenBoard (Telex, VNI & 7 ngôn ngữ Latin) cùng font Be Vietnam Pro được cấu hình sẵn.",
        "Chuyển nhanh Telex / VNI / 8 ngôn ngữ bằng phím Super+Space trên cả Wayland và X11 mà không cần cài đặt thêm.",
        "Vietnamese & 8 languages ready out of the box",
        "SenBoard (Telex, VNI & 7 global Latin languages) and Be Vietnam Pro typography pre-configured.",
        "Switch seamlessly with Super+Space across native desktop apps, browsers, and terminals.",
    ),
    (
        "NidoAgent AI & Email thông minh",
        "Bật hoặc tắt AI hoàn toàn theo quyền kiểm soát của bạn.",
        "Tích hợp NidoAI Gateway cục bộ, Geary Mail gọn nhẹ cùng Himalaya CLI Skill giúp AI hỗ trợ tóm tắt và soạn thảo thư an toàn.",
        "NidoAgent AI & lightweight Email",
        "Full user control over AI ON/OFF and personal provider accounts.",
        "Includes local NidoAI Gateway, lightweight Geary Mail, and Himalaya CLI skill for AI-assisted inbox workflows.",
    ),
    (
        "NidoOffice & NidoBox sẵn sàng làm việc",
        "Soạn thảo tài liệu Word, Excel, Slide, PDF và công cụ hệ thống Việt hóa.",
        "Hoàn thiện với NidoHub để quản lý ứng dụng bản địa .deb, cập nhật hệ thống và đồng bộ kỹ năng cho trợ lý AI.",
        "NidoOffice & NidoBox ready to work",
        "Native Office documents, OCR capture, LAN sharing, and Vietnamese archive tools.",
        "Manage native apps, updates, and AI skills from one place in NidoHub.",
    ),
]


def _render_slide_html(title: str, lead: str, body: str) -> str:
    return f"""<html>
  <head>
    <style>
body {{
  height: 600px;
  font-family: "Noto Sans", "Be Vietnam Pro", sans-serif;
}}
img {{
  height: 280px;
  width: 280px;
}}
table {{
  padding: 16% 80px;
  height: 600px;
}}
p {{
  margin-bottom: 12px;
  line-height: 1.5;
}}
.h1 {{
  font-size: 34px;
  font-weight: 700;
}}
.lead {{
  font-size: 18px;
  font-weight: 600;
}}
    </style>
  </head>
  <body>
    <table>
      <tr>
        <td style="padding-right: 36px;">
          <p class="h1">{title}</p>
          <p class="lead">{lead}</p>
          <p>{body}</p>
        </td>
        <td>
          <img src="nidoos-emblem.svg" />
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_rgb_png(path: Path, width: int, height: int, rgb: bytearray) -> None:
    """Write an RGB24 (color type 2) PNG with valid headers and scanlines."""
    stride = width * 3
    if len(rgb) != stride * height:
        raise ValueError(f"Expected {stride * height} bytes, got {len(rgb)}")

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        start = y * stride
        raw.extend(rgb[start : start + stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def write_rgba_png(path: Path, width: int, height: int, rgba: bytearray) -> None:
    """Write an RGBA32 (color type 6) PNG with valid headers and scanlines."""
    stride = width * 4
    if len(rgba) != stride * height:
        raise ValueError(f"Expected {stride * height} bytes, got {len(rgba)}")

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        start = y * stride
        raw.extend(rgba[start : start + stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def make_gradient_canvas(
    width: int,
    height: int,
    top_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
) -> bytearray:
    """Build a vertical gradient RGB buffer fast by repeating row patterns."""
    buf = bytearray(width * height * 3)
    stride = width * 3
    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        row = bytes((r, g, b)) * width
        buf[y * stride : (y + 1) * stride] = row
    return buf


def blend_pixel(
    buf: bytearray, width: int, x: int, y: int, color: tuple[int, int, int], alpha: float
) -> None:
    if alpha <= 0.0:
        return
    if alpha >= 1.0:
        idx = (y * width + x) * 3
        buf[idx] = color[0]
        buf[idx + 1] = color[1]
        buf[idx + 2] = color[2]
        return
    idx = (y * width + x) * 3
    inv = 1.0 - alpha
    buf[idx] = int(buf[idx] * inv + color[0] * alpha)
    buf[idx + 1] = int(buf[idx + 1] * inv + color[1] * alpha)
    buf[idx + 2] = int(buf[idx + 2] * inv + color[2] * alpha)


def draw_rounded_box(
    buf: bytearray,
    width: int,
    height: int,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    corner_r: float,
    fill_color: tuple[int, int, int] | None = None,
    fill_opacity: float = 1.0,
    stroke_color: tuple[int, int, int] | None = None,
    stroke_width: float = 0.0,
    stroke_opacity: float = 1.0,
) -> None:
    pad = stroke_width + 3.0
    x0 = max(0, int(math.floor(cx - half_w - pad)))
    x1 = min(width - 1, int(math.ceil(cx + half_w + pad)))
    y0 = max(0, int(math.floor(cy - half_h - pad)))
    y1 = min(height - 1, int(math.ceil(cy + half_h + pad)))
    bx = max(0.0, half_w - corner_r)
    by = max(0.0, half_h - corner_r)
    half_sw = stroke_width * 0.5
    for y in range(y0, y1 + 1):
        dy = abs(y - cy) - by
        for x in range(x0, x1 + 1):
            dx = abs(x - cx) - bx
            dist = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - corner_r
            if fill_color is not None and dist <= 1.0:
                cov = max(0.0, min(1.0, 0.5 - dist)) * fill_opacity
                blend_pixel(buf, width, x, y, fill_color, cov)
            if stroke_color is not None and stroke_width > 0.0:
                sdist = abs(dist) - half_sw
                if sdist <= 1.0:
                    scov = max(0.0, min(1.0, 0.5 - sdist)) * stroke_opacity
                    blend_pixel(buf, width, x, y, stroke_color, scov)


def draw_capsule(
    buf: bytearray,
    width: int,
    height: int,
    x_a: float,
    y_a: float,
    x_b: float,
    y_b: float,
    radius: float,
    color_a: tuple[int, int, int],
    color_b: tuple[int, int, int] | None = None,
    opacity: float = 1.0,
) -> None:
    """Draw an anti-aliased rounded line segment (capsule) with optional linear gradient."""
    c_b = color_b or color_a
    vx = x_b - x_a
    vy = y_b - y_a
    len_sq = vx * vx + vy * vy
    pad = radius + 2.0
    x0 = max(0, int(math.floor(min(x_a, x_b) - pad)))
    x1 = min(width - 1, int(math.ceil(max(x_a, x_b) + pad)))
    y0 = max(0, int(math.floor(min(y_a, y_b) - pad)))
    y1 = min(height - 1, int(math.ceil(max(y_a, y_b) + pad)))
    for y in range(y0, y1 + 1):
        py = y - y_a
        for x in range(x0, x1 + 1):
            px = x - x_a
            t = 0.0 if len_sq <= 1e-6 else max(0.0, min(1.0, (px * vx + py * vy) / len_sq))
            dist = math.hypot(px - vx * t, py - vy * t) - radius
            if dist <= 1.0:
                cov = max(0.0, min(1.0, 0.5 - dist)) * opacity
                col = (
                    int(color_a[0] + (c_b[0] - color_a[0]) * t),
                    int(color_a[1] + (c_b[1] - color_a[1]) * t),
                    int(color_a[2] + (c_b[2] - color_a[2]) * t),
                )
                blend_pixel(buf, width, x, y, col, cov)


def draw_disc(
    buf: bytearray,
    width: int,
    height: int,
    cx: float,
    cy: float,
    radius: float,
    color: tuple[int, int, int],
    opacity: float = 1.0,
) -> None:
    x0 = max(0, int(math.floor(cx - radius - 2)))
    x1 = min(width - 1, int(math.ceil(cx + radius + 2)))
    y0 = max(0, int(math.floor(cy - radius - 2)))
    y1 = min(height - 1, int(math.ceil(cy + radius + 2)))
    for y in range(y0, y1 + 1):
        dy = y - cy
        for x in range(x0, x1 + 1):
            dx = x - cx
            dist = math.hypot(dx, dy) - radius
            if dist <= 1.0:
                cov = max(0.0, min(1.0, 0.5 - dist)) * opacity
                blend_pixel(buf, width, x, y, color, cov)


def draw_nido_emblem(
    buf: bytearray,
    width: int,
    height: int,
    cx: float,
    cy: float,
    scale: float,
    with_badge: bool = True,
) -> None:
    """Draw the distinct geometric NidoOS 'N' crest emblem (zero Ubuntu resemblance)."""
    emerald_bot = (5, 150, 105)
    emerald_top = (52, 211, 153)
    slate_light = (226, 232, 240)
    amber_top = (251, 191, 36)
    amber_bot = (234, 88, 12)
    gold = (251, 191, 36)

    if with_badge:
        draw_rounded_box(
            buf,
            width,
            height,
            cx,
            cy,
            82.0 * scale,
            82.0 * scale,
            22.0 * scale,
            fill_color=(17, 24, 39),
            fill_opacity=0.96,
            stroke_color=(51, 65, 85),
            stroke_width=2.5 * scale,
            stroke_opacity=0.95,
        )

    dx = 36.0 * scale
    dy = 36.0 * scale
    stem_r = 10.0 * scale
    diag_r = 10.8 * scale

    # Left vertical pillar (emerald gradient)
    draw_capsule(buf, width, height, cx - dx, cy + dy, cx - dx, cy - dy, stem_r, emerald_bot, emerald_top, 1.0)
    # Right vertical pillar (crisp silver-slate)
    draw_capsule(buf, width, height, cx + dx, cy - dy, cx + dx, cy + dy, stem_r, slate_light, slate_light, 1.0)
    # Diagonal N crossbar (warm amber-to-orange)
    draw_capsule(buf, width, height, cx - dx, cy - dy, cx + dx, cy + dy, diag_r, amber_top, amber_bot, 1.0)
    # Top-right spark accent
    draw_disc(buf, width, height, cx + dx, cy - dy, 6.2 * scale, gold, 1.0)


def _apply_squircle_badge_rgba(rgb: bytearray, size: int) -> bytearray:
    """Apply rounded-squircle RGBA32 alpha mask and slate rim highlight to a square canvas."""
    w = h = size
    scale = size / 256.0
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    half_box = 114.0 * scale
    corner_r = 27.0 * scale
    rgba = bytearray(w * h * 4)
    for y in range(h):
        dy = abs(y - cy) - (half_box - corner_r)
        for x in range(w):
            dx = abs(x - cx) - (half_box - corner_r)
            dist = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - corner_r
            cov = max(0.0, min(1.0, 0.5 - dist))
            r_val = rgb[(y * w + x) * 3]
            g_val = rgb[(y * w + x) * 3 + 1]
            b_val = rgb[(y * w + x) * 3 + 2]
            if -2.5 * scale <= dist <= 0.6 * scale:
                rim = max(0.0, 1.0 - abs(dist + 0.9 * scale) / max(1.4 * scale, 0.5)) * 0.6
                r_val = int(r_val * (1.0 - rim) + 51 * rim)
                g_val = int(g_val * (1.0 - rim) + 65 * rim)
                b_val = int(b_val * (1.0 - rim) + 85 * rim)
            oi = (y * w + x) * 4
            rgba[oi] = r_val
            rgba[oi + 1] = g_val
            rgba[oi + 2] = b_val
            rgba[oi + 3] = int(cov * 255)
    return rgba


def render_nidoos_badge_rgba(size: int) -> bytearray:
    """Render a transparent RGBA32 rounded squircle NidoOS crest icon."""
    w = h = size
    rgb = make_gradient_canvas(w, h, (30, 41, 59), (11, 17, 32))
    scale = size / 256.0
    draw_nido_emblem(rgb, w, h, w * 0.5, h * 0.5, scale * 1.38, with_badge=False)
    return _apply_squircle_badge_rgba(rgb, size)


def render_nidofleet_badge_rgba(size: int) -> bytearray:
    """Render a transparent RGBA32 rounded squircle NidoOS Fleet shield & mesh nodes icon."""
    w = h = size
    rgb = make_gradient_canvas(w, h, (30, 41, 59), (11, 17, 32))
    scale = size / 256.0
    cx = w * 0.5
    draw_rounded_box(
        rgb, w, h, cx, h * 0.505, 68.0 * scale, 74.0 * scale, 26.0 * scale,
        fill_color=(15, 23, 42), fill_opacity=0.88,
        stroke_color=(20, 184, 166), stroke_width=8.5 * scale, stroke_opacity=0.98,
    )
    top = (cx, 96.0 * scale)
    left = (94.0 * scale, 152.0 * scale)
    right = (162.0 * scale, 152.0 * scale)
    draw_capsule(rgb, w, h, top[0], top[1], left[0], left[1], 5.0 * scale, (16, 185, 129), (52, 211, 153), 1.0)
    draw_capsule(rgb, w, h, top[0], top[1], right[0], right[1], 5.0 * scale, (226, 232, 240), (203, 213, 225), 1.0)
    draw_capsule(rgb, w, h, left[0], left[1], right[0], right[1], 4.0 * scale, (20, 184, 166), (20, 184, 166), 0.85)
    draw_disc(rgb, w, h, top[0], top[1], 16.0 * scale, (251, 191, 36), 1.0)
    draw_disc(rgb, w, h, left[0], left[1], 13.0 * scale, (52, 211, 153), 1.0)
    draw_disc(rgb, w, h, right[0], right[1], 13.0 * scale, (226, 232, 240), 1.0)
    return _apply_squircle_badge_rgba(rgb, size)


def generate_all(out_dir: Path = OUT_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    # 1. Plymouth watermark.png (256x256, pure black bg matching BackgroundStartColor=0x000000)
    w, h = 256, 256
    wm = make_gradient_canvas(w, h, (0, 0, 0), (0, 0, 0))
    draw_nido_emblem(wm, w, h, w / 2.0, h / 2.0, 1.15, with_badge=True)
    p_wm = out_dir / "watermark.png"
    write_rgb_png(p_wm, w, h, wm)
    generated.append(p_wm)

    # 2. GRUB/ISOLINUX splash.png (640x480 required for vesamenu.c32 & GRUB fallback)
    w, h = 640, 480
    sp = make_gradient_canvas(w, h, (9, 17, 29), (15, 23, 42))
    draw_rounded_box(
        sp, w, h, w / 2.0, h * 0.36, 120.0, 120.0, 32.0,
        stroke_color=(16, 185, 129), stroke_width=2.2, stroke_opacity=0.30,
    )
    draw_rounded_box(
        sp, w, h, w / 2.0, h * 0.36, 156.0, 156.0, 42.0,
        stroke_color=(13, 148, 136), stroke_width=1.4, stroke_opacity=0.16,
    )
    draw_nido_emblem(sp, w, h, w / 2.0, h * 0.36, 0.96, with_badge=True)
    p_sp = out_dir / "splash.png"
    write_rgb_png(p_sp, w, h, sp)
    generated.append(p_sp)

    # 3. GNOME desktop wallpaper.png (1920x1080) with Teal/Emerald NidoOS glow
    w, h = 1920, 1080
    wp = make_gradient_canvas(w, h, (9, 17, 29), (15, 23, 42))
    draw_rounded_box(
        wp, w, h, w / 2.0, h / 2.0, 260.0, 260.0, 72.0,
        stroke_color=(16, 185, 129), stroke_width=2.5, stroke_opacity=0.22,
    )
    draw_rounded_box(
        wp, w, h, w / 2.0, h / 2.0, 380.0, 380.0, 102.0,
        stroke_color=(13, 148, 136), stroke_width=1.8, stroke_opacity=0.14,
    )
    draw_nido_emblem(wp, w, h, w / 2.0, h / 2.0, 1.65, with_badge=True)
    p_wp = out_dir / "wallpaper.png"
    write_rgb_png(p_wp, w, h, wp)
    generated.append(p_wp)

    # 4. Transparent RGBA32 NidoOS logo (160x160) for initrd Plymouth overlay, GDM & About
    p_logo = out_dir / "nidoos-logo.png"
    write_rgba_png(p_logo, 160, 160, render_nidoos_badge_rgba(160))
    generated.append(p_logo)

    # 5. NidoOS GRUB2 graphical theme (shared by ISO Live Boot & installed dual-boot menu)
    grub_dir = out_dir.parent.parent / "grub" / "themes" / "nidoos"
    generated.extend(generate_grub_theme(grub_dir))

    return generated


def _render_rounded_panel_rgba(
    w: int,
    h: int,
    radius: float,
    fill_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int] | None = None,
    border_width: float = 1.0,
) -> bytearray:
    """Render an antialiased rounded RGBA panel suitable for GRUB2 9-slice pixmap styles."""
    buf = bytearray(w * h * 4)
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    hx = w / 2.0
    hy = h / 2.0
    r = min(radius, hx, hy)
    fr, fg, fb, fa = fill_rgba
    br, bg, bb, ba = border_rgba if border_rgba is not None else (0, 0, 0, 0)
    idx = 0
    for y in range(h):
        dy = abs(y - cy) - (hy - r)
        for x in range(w):
            dx = abs(x - cx) - (hx - r)
            out_d = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - r
            cov = max(0.0, min(1.0, 0.5 - out_d))
            if cov <= 0.0:
                idx += 4
                continue
            pr, pg, pb, pa = fr, fg, fb, int(round(fa * cov))
            if border_rgba is not None and ba > 0 and out_d > -(border_width + 0.5):
                b_cov = max(0.0, min(1.0, (out_d + border_width + 0.5))) * cov
                a_src = (ba / 255.0) * b_cov
                a_dst = pa / 255.0
                a_out = a_src + a_dst * (1.0 - a_src)
                if a_out > 1e-6:
                    pr = int(round((br * a_src + pr * a_dst * (1.0 - a_src)) / a_out))
                    pg = int(round((bg * a_src + pg * a_dst * (1.0 - a_src)) / a_out))
                    pb = int(round((bb * a_src + pb * a_dst * (1.0 - a_src)) / a_out))
                    pa = int(round(a_out * 255.0))
            buf[idx] = max(0, min(255, pr))
            buf[idx + 1] = max(0, min(255, pg))
            buf[idx + 2] = max(0, min(255, pb))
            buf[idx + 3] = max(0, min(255, pa))
            idx += 4
    return buf


def _write_nine_slice_rgba(
    theme_dir: Path,
    prefix: str,
    corner: int,
    fill_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int] | None = None,
    border_width: float = 1.0,
) -> list[Path]:
    """Emit all 9 GRUB2 pixmap slices (<prefix>_{nw,n,ne,w,c,e,sw,s,se}.png)."""
    mid = 8
    full_w = corner * 2 + mid
    full_h = corner * 2 + mid
    panel = _render_rounded_panel_rgba(full_w, full_h, float(corner), fill_rgba, border_rgba, border_width)

    def crop(x0: int, y0: int, cw: int, ch: int) -> bytearray:
        out = bytearray(cw * ch * 4)
        for row in range(ch):
            src_off = ((y0 + row) * full_w + x0) * 4
            dst_off = (row * cw) * 4
            out[dst_off : dst_off + cw * 4] = panel[src_off : src_off + cw * 4]
        return out

    xs = [(0, corner), (corner, mid), (corner + mid, corner)]
    ys = [(0, corner), (corner, mid), (corner + mid, corner)]
    names = [
        ("nw", "n", "ne"),
        ("w", "c", "e"),
        ("sw", "s", "se"),
    ]
    written: list[Path] = []
    for yi, (y0, ch) in enumerate(ys):
        for xi, (x0, cw) in enumerate(xs):
            p = theme_dir / f"{prefix}_{names[yi][xi]}.png"
            write_rgba_png(p, cw, ch, crop(x0, y0, cw, ch))
            written.append(p)
    return written


def generate_grub_theme(theme_dir: Path, nido_version: str = "") -> list[Path]:
    """Generate a compact, crisp NidoOS Teal-Slate GRUB2 graphical theme (UEFI & BIOS)."""
    theme_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    # 1. Background (1280x800, crisp deep slate with soft Teal radial accent halo at top-center)
    w, h = 1280, 800
    bg = make_gradient_canvas(w, h, (9, 17, 29), (15, 23, 42))
    cx, cy = w / 2.0, h * 0.21
    max_r = 340.0
    inv_r2 = 1.0 / (max_r * max_r)
    y_min = max(0, int(cy - max_r))
    y_max = min(h, int(cy + max_r) + 1)
    x_min = max(0, int(cx - max_r))
    x_max = min(w, int(cx + max_r) + 1)
    for y in range(y_min, y_max):
        dy2 = (y - cy) * (y - cy)
        row_off = y * w * 3
        for x in range(x_min, x_max):
            d2 = (x - cx) * (x - cx) + dy2
            if d2 >= max_r * max_r:
                continue
            falloff = 1.0 - math.sqrt(d2 * inv_r2)
            a = 0.11 * falloff * falloff
            off = row_off + x * 3
            bg[off] = int(bg[off] * (1.0 - a) + 16 * a)
            bg[off + 1] = int(bg[off + 1] * (1.0 - a) + 185 * a)
            bg[off + 2] = int(bg[off + 2] * (1.0 - a) + 129 * a)
    p_bg = theme_dir / "background.png"
    write_rgb_png(p_bg, w, h, bg)
    generated.append(p_bg)

    # 2. Centered NidoOS emblem badge (96x96 RGBA)
    p_logo = theme_dir / "logo.png"
    write_rgba_png(p_logo, 96, 96, render_nidoos_badge_rgba(96))
    generated.append(p_logo)

    # 3. Translucent Slate Glass menu card & terminal frame (9-slice)
    generated.extend(
        _write_nine_slice_rgba(
            theme_dir,
            "menu",
            corner=14,
            fill_rgba=(15, 23, 42, 208),
            border_rgba=(16, 185, 129, 76),
            border_width=1.0,
        )
    )

    # 4. NidoOS Teal active selection pill (9-slice)
    generated.extend(
        _write_nine_slice_rgba(
            theme_dir,
            "select",
            corner=10,
            fill_rgba=(13, 148, 136, 232),
            border_rgba=(52, 211, 153, 128),
            border_width=1.0,
        )
    )

    # 5. Slim Emerald countdown progress bar & Slate track (9-slice)
    generated.extend(
        _write_nine_slice_rgba(
            theme_dir,
            "progress_frame",
            corner=4,
            fill_rgba=(30, 41, 59, 195),
            border_rgba=(148, 163, 184, 52),
            border_width=1.0,
        )
    )
    generated.extend(
        _write_nine_slice_rgba(
            theme_dir,
            "progress_bar",
            corner=4,
            fill_rgba=(16, 185, 129, 240),
            border_rgba=(52, 211, 153, 160),
            border_width=1.0,
        )
    )

    # 6. Minimal, balanced NidoOS GRUB2 theme.txt (pure ASCII for 100% firmware font safety)
    ver_clean = nido_version.strip()
    title_line = f"NidoOS {ver_clean}" if ver_clean else "NidoOS"
    theme_txt = f"""# NidoOS Teal-Slate GRUB2 Boot Theme
title-text: ""
desktop-color: "#09111D"
desktop-image: "background.png"
desktop-image-scale-method: "crop"
desktop-image-h-align: "center"
desktop-image-v-align: "center"
terminal-left: "12%"
terminal-top: "14%"
terminal-width: "76%"
terminal-height: "72%"
terminal-border: "12"
terminal-box: "menu_*.png"

+ image {{
  left = 50%-48
  top = 11%
  width = 96
  height = 96
  file = "logo.png"
}}

+ label {{
  left = 20%
  top = 26%
  width = 60%
  height = 28
  align = "center"
  color = "#F8FAFC"
  text = "{title_line}"
}}

+ label {{
  left = 20%
  top = 31%
  width = 60%
  height = 22
  align = "center"
  color = "#94A3B8"
  text = "AI-Native Desktop"
}}

+ boot_menu {{
  left = 24%
  top = 39%
  width = 52%
  height = 36%
  menu_pixmap_style = "menu_*.png"
  item_color = "#CBD5E1"
  selected_item_color = "#FFFFFF"
  selected_item_pixmap_style = "select_*.png"
  item_height = 42
  item_padding = 16
  item_spacing = 8
  icon_width = 0
  icon_height = 0
  item_icon_space = 0
  scrollbar = false
}}

+ progress_bar {{
  id = "__timeout__"
  left = 28%
  top = 80%
  width = 44%
  height = 20
  show_text = true
  text = "@TIMEOUT_NOTIFICATION_SHORT@"
  text_color = "#94A3B8"
  bar_style = "progress_frame_*.png"
  highlight_style = "progress_bar_*.png"
}}

+ label {{
  left = 14%
  top = 89%
  width = 72%
  height = 22
  align = "center"
  color = "#64748B"
  text = "Enter: Boot   |   Up/Down: Select   |   E: Edit Options"
}}
"""
    p_theme = theme_dir / "theme.txt"
    p_theme.write_text(theme_txt, encoding="utf-8")
    generated.append(p_theme)
    return generated


def generate_hub_icons(hicolor_dir: Path) -> list[Path]:
    """Generate scalable SVG and 256x256 RGBA PNG app & OS brand icons."""
    generated: list[Path] = []
    rgba_256 = render_nidoos_badge_rgba(256)
    for icon_name in ("com.nidoholdings.NidoHub", "nidoos-logo", "distributor-logo"):
        svg_path = hicolor_dir / "scalable" / "apps" / f"{icon_name}.svg"
        png_path = hicolor_dir / "256x256" / "apps" / f"{icon_name}.png"
        svg_path.parent.mkdir(parents=True, exist_ok=True)
        svg_path.write_text(NIDOOS_LOGO_SVG, encoding="utf-8")
        write_rgba_png(png_path, 256, 256, rgba_256)
        generated.extend([svg_path, png_path])

    sym_path = hicolor_dir / "scalable" / "apps" / "nidoos-symbolic.svg"
    sym_path.write_text(NIDOOS_SYMBOLIC_SVG, encoding="utf-8")
    grid_path = hicolor_dir / "scalable" / "actions" / "nidoos-app-grid-symbolic.svg"
    grid_path.parent.mkdir(parents=True, exist_ok=True)
    grid_path.write_text(NIDOOS_APP_GRID_SYMBOLIC_SVG, encoding="utf-8")
    generated.extend([sym_path, grid_path])
    return generated


def generate_desktop_icons(hicolor_dir: Path) -> list[Path]:
    """Generate monochrome desktop top-bar symbolic icons into hicolor icon theme."""
    generated: list[Path] = []
    for subdir in ("status", "apps"):
        icon_path = hicolor_dir / "scalable" / subdir / "nidobox-symbolic.svg"
        icon_path.parent.mkdir(parents=True, exist_ok=True)
        icon_path.write_text(NIDOBOX_SYMBOLIC_SVG, encoding="utf-8")
        generated.append(icon_path)
    return generated


def generate_fleet_icons(hicolor_dir: Path) -> list[Path]:
    """Generate scalable SVG and 256x256 RGBA PNG launcher icons for NidoOS Fleet."""
    svg_path = hicolor_dir / "scalable" / "apps" / "com.nidoholdings.NidoFleet.svg"
    png_path = hicolor_dir / "256x256" / "apps" / "com.nidoholdings.NidoFleet.png"
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(NIDOFLEET_LOGO_SVG, encoding="utf-8")
    write_rgba_png(png_path, 256, 256, render_nidofleet_badge_rgba(256))
    return [svg_path, png_path]


def generate_desktop_provision_assets(provision_dir: Path) -> list[Path]:
    """Generate white-label SVG logos & localized HTML slides for ubuntu-desktop-bootstrap."""
    generated: list[Path] = []
    images_dir = provision_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    image_files = {
        "nidoos-logo-light.svg": _nidoos_wordmark_svg(dark=False),
        "nidoos-logo-dark.svg": _nidoos_wordmark_svg(dark=True),
        "nidoos-mascot-light.svg": NIDOOS_LOGO_SVG,
        "nidoos-mascot-dark.svg": NIDOOS_LOGO_SVG,
        "nidoos-storage-icon.svg": NIDOOS_STORAGE_ICON_SVG,
    }
    for fname, svg_text in image_files.items():
        p = images_dir / fname
        p.write_text(svg_text, encoding="utf-8")
        generated.append(p)

    for idx, (vi_title, vi_lead, vi_body, en_title, en_lead, en_body) in enumerate(
        INSTALLER_SLIDES, start=1
    ):
        sdir = provision_dir / "slides" / str(idx)
        sdir.mkdir(parents=True, exist_ok=True)
        emblem = sdir / "nidoos-emblem.svg"
        emblem.write_text(NIDOOS_LOGO_SVG, encoding="utf-8")
        vi_html_text = _render_slide_html(vi_title, vi_lead, vi_body)
        vi_html = sdir / "slide_vi_VN.html"
        vi_html.write_text(vi_html_text, encoding="utf-8")
        # Also write slide_vi.html because ubuntu-desktop-bootstrap's slides_provider
        # looks up slide_${Intl.defaultLocale}.html, which is 'vi' when selected in UI.
        vi_short_html = sdir / "slide_vi.html"
        vi_short_html.write_text(vi_html_text, encoding="utf-8")
        en_html = sdir / "slide_en_US.html"
        en_html.write_text(_render_slide_html(en_title, en_lead, en_body), encoding="utf-8")
        generated.extend([emblem, vi_html, vi_short_html, en_html])

    return generated


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate NidoOS branding PNG/SVG assets.")
    parser.add_argument(
        "--hub-icon-dir",
        type=Path,
        default=None,
        help="Optional hicolor icon theme root to write NidoHub & NidoOS icons into.",
    )
    parser.add_argument(
        "--desktop-icon-dir",
        type=Path,
        default=None,
        help="Optional hicolor icon theme root to write NidoOS desktop top-bar icons into.",
    )
    parser.add_argument(
        "--fleet-icon-dir",
        type=Path,
        default=None,
        help="Optional hicolor icon theme root to write NidoOS Fleet launcher icons into.",
    )
    parser.add_argument(
        "--desktop-provision-dir",
        type=Path,
        default=None,
        help="Optional /usr/share/desktop-provision staging dir for installer white-label SVGs & slides.",
    )
    parser.add_argument(
        "--grub-theme-dir",
        type=Path,
        default=None,
        help="Optional GRUB2 theme destination directory (writes NidoOS Teal-Slate theme.txt + PNG slices).",
    )
    parser.add_argument(
        "--grub-version",
        type=str,
        default="",
        help="Optional NidoOS version label embedded in GRUB2 theme.txt.",
    )
    args = parser.parse_args()

    if args.hub_icon_dir is not None:
        files = generate_hub_icons(args.hub_icon_dir)
    elif args.desktop_icon_dir is not None:
        files = generate_desktop_icons(args.desktop_icon_dir)
    elif args.fleet_icon_dir is not None:
        files = generate_fleet_icons(args.fleet_icon_dir)
    elif args.desktop_provision_dir is not None:
        files = generate_desktop_provision_assets(args.desktop_provision_dir)
    elif args.grub_theme_dir is not None:
        files = generate_grub_theme(args.grub_theme_dir, nido_version=args.grub_version)
    else:
        target = Path(os.environ.get("NIDO_ASSETS_DIR", str(OUT_DIR)))
        files = generate_all(target)
    for f in files:
        print(f"Generated {f} ({f.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
