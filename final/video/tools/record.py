#!/usr/bin/env python3
"""Scripted demo recorder (Playwright + Chrome DevTools screencast).

A scene file is a Python module with `async def run(d: Demo)`. Each `d.cap(zh, en)`
call opens a caption at the current moment and closes the previous one, so the
subtitles line up with what is on screen without any manual timing.

    python3 final/video/tools/record.py final/video/scenes/s02_cart.py
    python3 final/video/tools/record.py SCENE --headed --base http://localhost:5173

Output (final/video/recordings/<scene-name>/):
    raw.mp4         1920x1080 30fps, high quality (screencast JPEG q=92)
    captions.json   [{"start": s, "end": s, "zh": "...", "en": "..."}], seconds from start
"""
import argparse
import asyncio
import base64
import importlib.util
import json
import math
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

FFMPEG = shutil.which("ffmpeg", path="/opt/homebrew/bin") or "ffmpeg"
VIDEO_DIR = Path(__file__).resolve().parents[1]
W, H, FPS = 1920, 1080, 30          # output video size
VW, VH, DSF = 1280, 720, 1.5        # CSS viewport × device scale = 1920×1080 (UI appears 1.5× larger)

# QWERTY adjacent keys for realistic occasional typos (never used in passwords).
ADJACENT = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}

# Visible cursor + click ripple (headless screencasts have no OS cursor).
CURSOR_JS = r"""
(() => {
  if (window.__demoCursor) return; window.__demoCursor = true;
  const mk = () => {
    if (document.getElementById('__demo_cursor') || !document.body) return;
    const c = document.createElement('div');
    c.id = '__demo_cursor';
    c.innerHTML = '<svg width="34" height="34" viewBox="0 0 24 24"><path d="M4 2l15 11-6.5 1.2L16 21l-3 1.4-3.4-6.6L4 20z" fill="#fff" stroke="#222" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, {position:'fixed', left:'-100px', top:'-100px', zIndex:2147483647,
      pointerEvents:'none', transform:'translate(-6px,-3px)', filter:'drop-shadow(0 2px 3px rgba(0,0,0,.35))'});
    document.body.appendChild(c);
    const p = JSON.parse(sessionStorage.getItem('__demo_xy') || 'null');
    if (p) { c.style.left = p[0] + 'px'; c.style.top = p[1] + 'px'; }
  };
  document.addEventListener('DOMContentLoaded', mk); mk();
  addEventListener('mousemove', e => {
    mk(); const c = document.getElementById('__demo_cursor'); if (!c) return;
    c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
    sessionStorage.setItem('__demo_xy', JSON.stringify([e.clientX, e.clientY]));
  }, true);
  addEventListener('mousedown', e => {
    const r = document.createElement('div');
    Object.assign(r.style, {position:'fixed', left:(e.clientX-22)+'px', top:(e.clientY-22)+'px', width:'44px', height:'44px',
      borderRadius:'50%', border:'3px solid #E88D67', background:'rgba(232,141,103,.25)', zIndex:2147483646,
      pointerEvents:'none', transition:'transform .45s ease-out, opacity .45s ease-out'});
    document.body.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 500);
  }, true);
})();
"""


def _clamp(val, lo, hi):
    return max(lo, min(hi, val))


def _is_cjk(ch):
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
    )


def _split_runs(text):
    """Split text into contiguous (is_cjk, substr) runs."""
    if not text:
        return []
    runs = []
    cur_cjk = _is_cjk(text[0])
    buf = [text[0]]
    for ch in text[1:]:
        flag = _is_cjk(ch)
        if flag == cur_cjk:
            buf.append(ch)
        else:
            runs.append((cur_cjk, "".join(buf)))
            cur_cjk = flag
            buf = [ch]
    runs.append((cur_cjk, "".join(buf)))
    return runs


class Demo:
    """Helpers a scene uses. Interactions mimic a real person using the site."""

    def __init__(self, page, base, t0, seed="demo"):
        self.page, self.base, self.t0 = page, base.rstrip("/"), t0
        self.rng = random.Random(seed)
        self.captions, self._open = [], None
        self.x = VW / 2 + self.rng.uniform(-90, 90)
        self.y = VH / 2 + self.rng.uniform(-60, 60)

    # ---- captions ----
    def now(self):
        return time.time() - self.t0

    def cap(self, zh, en):
        """Start a new bilingual caption (ends the previous one)."""
        self.end_cap()
        self._open = {"start": round(self.now(), 3), "zh": zh, "en": en}

    def end_cap(self):
        if self._open:
            self._open["end"] = round(self.now(), 3)
            self.captions.append(self._open)
            self._open = None

    # ---- low-level human motion primitives ----
    async def _bezier_move(self, tx, ty, duration, arc_scale=None):
        """Move cursor from (self.x, self.y) to (tx, ty) along a cubic Bézier curve."""
        x0, y0 = self.x, self.y
        tx, ty = _clamp(tx, 2.0, VW - 2.0), _clamp(ty, 2.0, VH - 2.0)
        dx, dy = tx - x0, ty - y0
        dist = math.hypot(dx, dy)
        if dist < 1.5:
            await self.page.mouse.move(tx, ty)
            self.x, self.y = tx, ty
            return

        ux, uy = dx / dist, dy / dist
        px, py = -uy, ux
        sign = self.rng.choice((-1.0, 1.0))
        lo, hi = (0.05, 0.15) if arc_scale is None else arc_scale
        off1 = sign * dist * self.rng.uniform(lo, hi)
        off2 = sign * dist * self.rng.uniform(lo * 0.85, hi * 0.95)
        t1 = self.rng.uniform(0.25, 0.40)
        t2 = self.rng.uniform(0.60, 0.78)
        x1, y1 = x0 + dx * t1 + px * off1, y0 + dy * t1 + py * off1
        x2, y2 = x0 + dx * t2 + px * off2, y0 + dy * t2 + py * off2

        n_steps = max(2, int(round(duration / 0.016)))
        for i in range(1, n_steps + 1):
            u = i / n_steps
            # Quintic ease-in-out: slow start, fast middle, slow settle.
            s = u * u * u * (u * (u * 6.0 - 15.0) + 10.0)
            mt = 1.0 - s
            bx = mt * mt * mt * x0 + 3 * mt * mt * s * x1 + 3 * mt * s * s * x2 + s * s * s * tx
            by = mt * mt * mt * y0 + 3 * mt * mt * s * y1 + 3 * mt * s * s * y2 + s * s * s * ty
            bx, by = _clamp(bx, 1.0, VW - 1.0), _clamp(by, 1.0, VH - 1.0)
            await self.page.mouse.move(bx, by)
            self.x, self.y = bx, by
            if i < n_steps:
                await self.page.wait_for_timeout(16)

    async def _move_xy(self, tx, ty, target_width=64.0, overshoot=True, duration=None):
        """Fitts's-law curved move with slight overshoot + correction on long moves."""
        tx, ty = _clamp(tx, 2.0, VW - 2.0), _clamp(ty, 2.0, VH - 2.0)
        dist = math.hypot(tx - self.x, ty - self.y)
        if dist < 2.0:
            await self.page.mouse.move(tx, ty)
            self.x, self.y = tx, ty
            return

        if duration is None:
            fitts = 0.25 + 0.12 * math.log2(1.0 + dist / max(target_width, 16.0))
            duration = _clamp(fitts, 0.25, 1.1) * self.rng.uniform(0.85, 1.15)

        if overshoot and dist > 400.0:
            ux, uy = (tx - self.x) / dist, (ty - self.y) / dist
            px, py = -uy, ux
            ov = self.rng.uniform(6.0, 16.0)
            wob = self.rng.uniform(-4.0, 4.0)
            ox = _clamp(tx + ux * ov + px * wob, 2.0, VW - 2.0)
            oy = _clamp(ty + uy * ov + py * wob, 2.0, VH - 2.0)
            await self._bezier_move(ox, oy, duration)
            await self.page.wait_for_timeout(self.rng.randint(20, 48))
            await self._bezier_move(tx, ty, self.rng.uniform(0.08, 0.14), arc_scale=(0.02, 0.06))
        else:
            await self._bezier_move(tx, ty, duration)

    async def _wheel_momentum(self, dx, dy):
        """Emit decaying mouse.wheel ticks summing to (dx, dy)."""
        mag = max(abs(dx), abs(dy))
        if mag < 1:
            return
        n = max(5, min(14, int(mag / 50) + 4))
        weights = [(0.76 ** i) * self.rng.uniform(0.86, 1.14) for i in range(n)]
        total_w = sum(weights)
        for i, w in enumerate(weights):
            frac = w / total_w
            await self.page.mouse.wheel(dx * frac, dy * frac)
            delay_ms = int((20 + 26 * (i / max(n - 1, 1))) * self.rng.uniform(0.85, 1.15))
            await self.page.wait_for_timeout(delay_ms)

    async def _scroll_info(self, loc):
        """Find closest vertical and horizontal scrollable ancestors (stopping at position:fixed)."""
        try:
            return await loc.evaluate("""el => {
                let v = null, h = null, inFixed = false;
                let p = el.parentElement;
                while (p && p !== document.body && p !== document.documentElement) {
                    const cs = getComputedStyle(p);
                    const r = p.getBoundingClientRect();
                    if (!v && (cs.overflowY === 'auto' || cs.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 4 && r.width > 60 && r.height > 60) {
                        v = {x: r.left, y: r.top, w: r.width, h: r.height};
                    }
                    if (!h && (cs.overflowX === 'auto' || cs.overflowX === 'scroll') && p.scrollWidth > p.clientWidth + 4 && r.width > 60 && r.height > 40) {
                        h = {x: r.left, y: r.top, w: r.width, h: r.height};
                    }
                    if (cs.position === 'fixed') {
                        inFixed = true;
                        break;
                    }
                    p = p.parentElement;
                }
                return {v, h, inFixed};
            }""")
        except Exception:
            return {"v": None, "h": None, "inFixed": False}

    async def _cursor_over_number_input(self):
        """Check whether cursor is over an <input type='number'> (wheel would spin its value)."""
        try:
            return await self.page.evaluate("""([x, y]) => {
                const el = document.elementFromPoint(x, y);
                return !!(el && el.tagName === 'INPUT' && el.type === 'number');
            }""", [self.x, self.y])
        except Exception:
            return False

    async def _place_cursor_for_scroll(self, box=None):
        """Place cursor over the scrollable area (and never over a number input)."""
        if box:
            x_lo = max(box["x"] + 20, 16)
            x_hi = min(box["x"] + box["w"] - 20, VW - 16)
            y_lo = max(box["y"] + 20, 16)
            y_hi = min(box["y"] + box["h"] - 20, VH - 16)
            if x_lo < x_hi and y_lo < y_hi:
                inside = x_lo <= self.x <= x_hi and y_lo <= self.y <= y_hi
                if not inside or await self._cursor_over_number_input():
                    # Pick a spot inside the box; prefer near left/right edge if trying to avoid inputs.
                    tx = self.rng.uniform(x_lo, x_lo + min(80, (x_hi - x_lo) * 0.35)) if await self._cursor_over_number_input() else self.rng.uniform(x_lo, x_hi)
                    ty = self.rng.uniform(y_lo, y_hi)
                    await self._move_xy(tx, ty, target_width=140, overshoot=False)
            return

        # Default: main content area (clear of top nav bar and back-office sidebar).
        inside = 320 <= self.x <= VW - 140 and 150 <= self.y <= VH - 120
        if not inside or await self._cursor_over_number_input():
            await self._move_xy(self.rng.uniform(440, 960), self.rng.uniform(240, 520),
                                target_width=180, overshoot=False)

    def _resolve(self, target):
        loc = self.page.locator(target) if isinstance(target, str) else target
        return loc.first

    async def _ensure_in_view(self, loc, center=False):
        """Bring `loc` into view (vertically and horizontally) using wheel ticks only."""
        info = await self._scroll_info(loc)
        v_box, h_box, in_fixed = info["v"], info["h"], info["inFixed"]

        # Vertical scroll (skip if inside a non-scrollable fixed overlay like header/small modal).
        if not (in_fixed and v_box is None):
            if v_box:
                top_margin = max(v_box["y"] + 28.0, 28.0)
                bottom_margin = min(v_box["y"] + v_box["h"] - 28.0, VH - 28.0)
            else:
                top_margin, bottom_margin = 100.0, VH - 80.0
            view_h = max(bottom_margin - top_margin, 120.0)
            view_mid = top_margin + view_h * 0.45

            for _ in range(12):
                b = await loc.bounding_box()
                if not b:
                    await self.page.wait_for_timeout(100)
                    b = await loc.bounding_box()
                    if not b:
                        break
                el_top, el_bot, el_h = b["y"], b["y"] + b["height"], b["height"]
                tall = el_h > view_h
                if not center:
                    in_view = (el_top >= top_margin and el_bot <= bottom_margin) or (
                        tall and top_margin - 20 <= el_top <= bottom_margin - 120
                    )
                else:
                    if tall:
                        in_view = top_margin <= el_top <= top_margin + 130
                    else:
                        mid = el_top + el_h / 2
                        in_view = el_top >= top_margin and el_bot <= bottom_margin and abs(mid - view_mid) <= 130
                if in_view:
                    break

                if tall:
                    desired_top = top_margin + self.rng.uniform(25, 70)
                    dy = el_top - desired_top
                else:
                    desired_mid = top_margin + view_h * self.rng.uniform(0.38, 0.52)
                    dy = (el_top + el_h / 2) - desired_mid

                if abs(dy) > 520:
                    dy = math.copysign(self.rng.uniform(420, 520), dy)
                elif abs(dy) < 60:
                    dy = math.copysign(60, dy)

                await self._place_cursor_for_scroll(v_box)
                await self._wheel_momentum(0, dy)
                await self.page.wait_for_timeout(self.rng.randint(70, 140))

                b2 = await loc.bounding_box()
                if not b2 or abs(b2["y"] - b["y"]) < 2.0:
                    break

        # Horizontal scroll inside overflow-x containers (e.g. wide back-office tables).
        if h_box:
            # Re-measure container rect after any vertical scroll.
            info = await self._scroll_info(loc)
            h_box = info["h"]
        if h_box:
            left_margin = max(h_box["x"] + 20.0, 20.0)
            right_margin = min(h_box["x"] + h_box["w"] - 20.0, VW - 20.0)
            for _ in range(8):
                b = await loc.bounding_box()
                if not b:
                    break
                el_left, el_right = b["x"], b["x"] + b["width"]
                if el_left >= left_margin and el_right <= right_margin:
                    break
                if el_right > right_margin:
                    dx = (el_right - right_margin) + self.rng.uniform(24, 60)
                else:
                    dx = (el_left - left_margin) - self.rng.uniform(24, 60)
                if abs(dx) > 400:
                    dx = math.copysign(self.rng.uniform(300, 400), dx)
                elif abs(dx) < 50:
                    dx = math.copysign(50, dx)
                await self._place_cursor_for_scroll(h_box)
                await self._wheel_momentum(dx, 0)
                await self.page.wait_for_timeout(self.rng.randint(70, 140))
                b2 = await loc.bounding_box()
                if not b2 or abs(b2["x"] - b["x"]) < 2.0:
                    break

    async def _loc(self, target):
        loc = self._resolve(target)
        await loc.wait_for(state="visible")
        await self._ensure_in_view(loc)
        return loc

    async def _press_click(self, pause=None):
        """Human hover pause → press → hold → release at current cursor position."""
        hover_s = self.rng.uniform(0.12, 0.35) if pause is None else pause
        if hover_s > 0:
            await self.page.wait_for_timeout(int(hover_s * 1000))
        await self.page.mouse.down()
        await self.page.wait_for_timeout(self.rng.randint(60, 130))
        await self.page.mouse.up()

    # ---- public scene actions ----
    async def wait(self, sec=1.0):
        """Pause while keeping the cursor subtly alive with small slow drifts."""
        if sec <= 0:
            return
        if sec <= 0.25:
            await self.page.wait_for_timeout(int(sec * 1000))
            return

        end_t = time.monotonic() + sec
        while True:
            rem = end_t - time.monotonic()
            if rem <= 0.02:
                break
            still = min(rem, self.rng.uniform(0.28, 0.72))
            await self.page.wait_for_timeout(int(still * 1000))
            rem = end_t - time.monotonic()
            if rem <= 0.24:
                if rem > 0.01:
                    await self.page.wait_for_timeout(int(rem * 1000))
                break

            if rem > 0.65 and self.rng.random() < 0.28:
                # Occasional slow drift (30–120 px) biased gently toward the content center.
                dist = self.rng.uniform(30, 120)
                cx = self.rng.uniform(320, VW - 240)
                cy = self.rng.uniform(180, VH - 180)
                ang = math.atan2(cy - self.y, cx - self.x) + self.rng.uniform(-1.1, 1.1)
                tx = _clamp(self.x + math.cos(ang) * dist, 60, VW - 60)
                ty = _clamp(self.y + math.sin(ang) * dist, 90, VH - 60)
                dur = min(rem - 0.05, self.rng.uniform(0.45, 0.85))
                await self._bezier_move(tx, ty, dur, arc_scale=(0.04, 0.12))
            else:
                # Small micro-drift (4–18 px).
                dist = self.rng.uniform(4, 18)
                ang = self.rng.uniform(0, math.tau)
                tx = _clamp(self.x + math.cos(ang) * dist, 40, VW - 40)
                ty = _clamp(self.y + math.sin(ang) * dist, 40, VH - 40)
                dur = min(rem - 0.03, self.rng.uniform(0.18, 0.36))
                await self._bezier_move(tx, ty, dur, arc_scale=(0.02, 0.08))

    async def read(self, target, sec=2.0):
        """Hover over a region and drift slowly across it as if reading."""
        loc = await self._loc(target)
        b = await loc.bounding_box()
        if not b:
            await self.wait(sec)
            return

        x_lo = _clamp(b["x"] + b["width"] * 0.12, 20, VW - 20)
        x_hi = _clamp(b["x"] + b["width"] * 0.85, x_lo + 10, VW - 20)
        y_lo = _clamp(b["y"] + min(b["height"] * 0.18, 36), 90, VH - 40)
        y_hi = _clamp(b["y"] + min(b["height"] * 0.82, VH - b["y"] - 40), y_lo + 10, VH - 40)

        end_t = time.monotonic() + max(sec, 0.4)
        start_x = self.rng.uniform(x_lo, x_lo + (x_hi - x_lo) * 0.35)
        start_y = self.rng.uniform(y_lo, y_lo + (y_hi - y_lo) * 0.35)
        await self._move_xy(start_x, start_y, target_width=max(b["width"] * 0.5, 80), overshoot=False)

        sweeps = max(1, min(3, int(sec / 1.1)))
        for s_idx in range(sweeps):
            rem = end_t - time.monotonic()
            if rem <= 0.15:
                break
            await self.page.wait_for_timeout(int(min(rem * 0.25, self.rng.uniform(0.15, 0.35)) * 1000))
            rem = end_t - time.monotonic()
            if rem <= 0.15:
                break
            frac_y = (s_idx + 1) / (sweeps + 0.5)
            ny = _clamp(y_lo + (y_hi - y_lo) * frac_y + self.rng.uniform(-12, 12), y_lo, y_hi)
            nx = self.rng.uniform(x_lo + (x_hi - x_lo) * 0.45, x_hi) if s_idx % 2 == 0 else self.rng.uniform(x_lo, x_lo + (x_hi - x_lo) * 0.45)
            dur = min(rem * 0.75, self.rng.uniform(0.55, 1.0))
            await self._bezier_move(nx, ny, dur, arc_scale=(0.03, 0.09))

        rem = end_t - time.monotonic()
        if rem > 0.05:
            await self.wait(rem)

    async def goto(self, path="/", wait=1.2):
        """Navigate directly — use only for the first page of a scene."""
        url = path if "://" in path else self.base + path
        await self.page.goto(url, wait_until="load")
        try:
            await self.page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass  # 首頁／寵物動畫或 Vite HMR 可能持續連線，等不到 networkidle 就繼續
        await self.page.mouse.move(self.x, self.y)
        await self.wait(wait)

    async def nav(self, name, after=1.0):
        """Click a link in the top navigation bar (商品 / 寵物小屋 / 商店 / 我的訂單 / 登入)."""
        link = self.page.locator("header.navigation-bar").get_by_role("link", name=name, exact=True)
        await self.click(link, after=after)

    async def cart(self, after=1.0):
        """Click the cart icon link in the top navigation bar."""
        link = self.page.locator('header.navigation-bar a[aria-label^="購物車"]')
        await self.click(link, after=after)

    async def account_menu(self, item, after=1.0):
        """Open the top-bar account dropdown and click a menu item."""
        btn = self.page.locator('header.navigation-bar button[aria-label="帳號選單"]')
        await self.click(btn, after=0.35)
        menu_item = self.page.locator(".navigation-bar__dropdown").get_by_role("menuitem", name=item, exact=True)
        await self.click(menu_item, after=after)

    async def sidebar(self, name, after=1.0):
        """Click a link in the back-office sidebar (staff / admin)."""
        link = self.page.locator("aside.bo-sidebar a", has_text=name)
        await self.click(link, after=after)

    async def move_to(self, target):
        loc = await self._loc(target)
        b = await loc.bounding_box()
        if not b:
            await self.page.wait_for_timeout(120)
            b = await loc.bounding_box()
        # Land on a random point inside the element's inner ~60% box.
        tx = b["x"] + b["width"] * self.rng.uniform(0.20, 0.80)
        ty = b["y"] + b["height"] * self.rng.uniform(0.20, 0.80)
        tx = _clamp(tx, max(b["x"] + 3.0, 2.0), min(b["x"] + b["width"] - 3.0, VW - 2.0))
        ty = _clamp(ty, max(b["y"] + 3.0, 2.0), min(b["y"] + b["height"] - 3.0, VH - 2.0))
        await self._move_xy(tx, ty, target_width=b["width"], overshoot=True)
        return loc

    async def click(self, target, pause=None, after=0.8):
        loc = await self.move_to(target)
        await self._press_click(pause=pause)
        await self.wait(after)
        return loc

    async def hover(self, target, after=0.8):
        await self.move_to(target)
        await self.wait(after)

    async def type(self, target, text, delay=None, clear=True, after=0.5, password=None):
        """Click field, clear if needed, and type with human cadence (IME chunks for CJK)."""
        loc = await self.click(target, after=0.0)
        await self.page.wait_for_timeout(self.rng.randint(120, 240))

        input_type = ((await loc.get_attribute("type")) or "").lower()
        is_password = password if password is not None else (input_type == "password")
        is_number = input_type == "number"

        if clear:
            try:
                existing = await loc.input_value()
            except Exception:
                existing = ""
            if existing:
                await self.page.keyboard.press("ControlOrMeta+A")
                await self.page.wait_for_timeout(self.rng.randint(140, 240))
                await self.page.keyboard.press("Backspace")
                await self.page.wait_for_timeout(self.rng.randint(120, 220))

        mean_ms = float(delay) if delay is not None else 108.0
        typo_done = False

        for is_cjk, run_text in _split_runs(str(text)):
            if is_cjk:
                idx = 0
                while idx < len(run_text):
                    rem = len(run_text) - idx
                    if rem <= 4:
                        k = rem
                    elif rem == 5:
                        k = self.rng.choice((2, 3))
                    else:
                        k = self.rng.randint(2, 4)
                    chunk = run_text[idx:idx + k]
                    idx += k
                    await self.page.wait_for_timeout(self.rng.randint(300, 700))
                    await self.page.keyboard.insert_text(chunk)
            else:
                for ch in run_text:
                    ms = int(math.exp(self.rng.gauss(math.log(max(mean_ms, 50.0)), 0.30)))
                    ms = _clamp(ms, 40, 300)
                    if self.rng.random() < (1.0 / 12.0):
                        ms += self.rng.randint(200, 460)
                    await self.page.wait_for_timeout(ms)

                    if (
                        not is_password
                        and not is_number
                        and not typo_done
                        and len(str(text)) >= 4
                        and ch.lower() in ADJACENT
                        and self.rng.random() < 0.065
                    ):
                        wrong = self.rng.choice(ADJACENT[ch.lower()])
                        if ch.isupper():
                            wrong = wrong.upper()
                        await self.page.keyboard.type(wrong)
                        await self.page.wait_for_timeout(self.rng.randint(180, 340))
                        await self.page.keyboard.press("Backspace")
                        await self.page.wait_for_timeout(self.rng.randint(100, 200))
                        typo_done = True

                    await self.page.keyboard.type(ch)
                    if ch in " ,.!?-@/_:()":
                        await self.page.wait_for_timeout(self.rng.randint(200, 500))

        await self.wait(after)

    async def fill(self, target, value, after=0.6):
        """Set a field at once (date inputs, etc.) after moving and clicking like a person."""
        loc = await self.click(target, after=0.0)
        await self.page.wait_for_timeout(self.rng.randint(140, 260))
        await loc.fill(str(value))
        await self.wait(after)

    async def check(self, target, after=0.6):
        loc = await self.move_to(target)
        if not await loc.is_checked():
            await self._press_click()
        await self.wait(after)

    async def press(self, key, after=0.8):
        await self.page.keyboard.press(key)
        await self.wait(after)

    async def select(self, target, value, after=0.8):
        """Move to <select>, click to open, pause, pick option, pause."""
        loc = await self.click(target, after=0.0)
        await self.page.wait_for_timeout(self.rng.randint(260, 440))
        await loc.select_option(str(value))
        await self.page.wait_for_timeout(self.rng.randint(140, 260))
        await self.wait(after)

    async def scroll(self, dy=500, after=0.6):
        """Human wheel scroll with decaying momentum; dy > 0 scrolls down."""
        await self._place_cursor_for_scroll()
        jittered = dy * self.rng.uniform(0.95, 1.05)
        await self._wheel_momentum(0, jittered)
        await self.wait(after)

    async def scroll_to(self, target, after=0.8):
        """Scroll `target` into view using wheel ticks (never scrollIntoView)."""
        loc = self._resolve(target)
        await loc.wait_for(state="visible")
        await self._ensure_in_view(loc, center=True)
        await self.wait(after)

    async def highlight(self, target, sec=1.5):
        """Draw an orange box around an element for `sec` seconds."""
        loc = await self._loc(target)
        await loc.evaluate("""(e, ms) => { const o = e.style.outline, f = e.style.outlineOffset;
            e.style.outline = '4px solid #E88D67'; e.style.outlineOffset = '4px';
            setTimeout(() => { e.style.outline = o; e.style.outlineOffset = f; }, ms); }""", int(sec * 1000))
        await self.wait(sec)


def load_scene(path):
    spec = importlib.util.spec_from_file_location("scene", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def frames_to_mp4(frames, t0, t_end, fdir):
    """frames: [(wall_ts, jpg_path)] at irregular times (screencast only sends changes).
    Resample onto an exact 30 fps grid: output frame k shows the latest frame with ts <= t0 + k/FPS."""
    seq = fdir / "seq"
    seq.mkdir()
    i, n_out = 0, int((t_end - t0) * FPS) + 1
    for k in range(n_out):
        t = t0 + k / FPS
        while i + 1 < len(frames) and frames[i + 1][0] <= t:
            i += 1
        (seq / f"{k:06d}.jpg").hardlink_to(frames[i][1])
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(seq / "%06d.jpg"),
                    "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=white,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "17", str(fdir / "raw.mp4")], check=True)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--base", default="http://localhost:5173")
    ap.add_argument("--headed", action="store_true", help="show the browser window while recording")
    ap.add_argument("--out", help="output dir (default recordings/<scene name>)")
    a = ap.parse_args()

    scene_path = Path(a.scene).resolve()
    scene = load_scene(scene_path)
    out = Path(a.out) if a.out else VIDEO_DIR / "recordings" / scene_path.stem
    fdir = out / "frames"
    shutil.rmtree(out, ignore_errors=True)
    fdir.mkdir(parents=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=not a.headed,
                                          args=[f"--window-size={VW},{VH + 140}"])
        ctx = await browser.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=DSF,
                                        locale="zh-TW", **getattr(scene, "CONTEXT", {}))
        await ctx.add_init_script(CURSOR_JS)
        page = await ctx.new_page()
        page.on("dialog", lambda dlg: asyncio.ensure_future(dlg.accept()))   # e.g. "確定要取消此訂單嗎？"
        cdp = await ctx.new_cdp_session(page)

        frames, n = [], 0

        def on_frame(ev):
            nonlocal n
            n += 1
            fp = fdir / f"{n:06d}.jpg"
            fp.write_bytes(base64.b64decode(ev["data"]))
            frames.append((ev["metadata"]["timestamp"], fp))
            asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]}))

        cdp.on("Page.screencastFrame", on_frame)
        if hasattr(scene, "setup"):          # e.g. log in before the clock starts
            await scene.setup(page, a.base)
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                                "maxWidth": W, "maxHeight": H, "everyNthFrame": 1})
        await page.wait_for_timeout(300)
        t0 = min(f[0] for f in frames) if frames else time.time()
        d = Demo(page, a.base, t0, seed=scene_path.stem)
        try:
            await scene.run(d)
            await d.wait(getattr(scene, "TAIL", 1.0))
        finally:
            d.end_cap()
            t_end = time.time()
            await cdp.send("Page.stopScreencast")
            await browser.close()

    if not frames:
        sys.exit("no frames captured")
    frames.sort()
    frames_to_mp4(frames, t0, t_end, fdir)
    (fdir / "raw.mp4").rename(out / "raw.mp4")
    (out / "captions.json").write_text(json.dumps(d.captions, ensure_ascii=False, indent=2))
    shutil.rmtree(fdir)
    print(f"✓ {out/'raw.mp4'}  ({t_end - t0:.1f}s, {n} frames, {len(d.captions)} captions)")


if __name__ == "__main__":
    asyncio.run(main())
