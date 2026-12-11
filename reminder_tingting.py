"""TingTing build martial-skill Red/Blue color state machine and display helpers.

Pure Python (no OpenCV/PIL/Tk dependency) so logic can be unit-tested on any platform.
"""
from __future__ import annotations

import math
import threading


VK_LBUTTON = 0x01
VK_RBUTTON = 0x02

TINGTING_SKILL_VK = {
    "Q": 0x51,
    "E": 0x45,
    "R": 0x52,
    "F": 0x46,
    "T": 0x54,
    "G": 0x47,
    "C": 0x43,
    "V": 0x56,
    "Z": 0x5A,
    "X": 0x58,
    "1": 0x31,
    "2": 0x32,
    "3": 0x33,
    "4": 0x34,
    "5": 0x35,
    "~": 0xC0,
    "Tab": 0x09,
    "Shift": 0x10,
    "Alt": 0x12,
    "Mouse4": 0x05,
    "Mouse5": 0x06,
}
TINGTING_SKILL_CHOICES = tuple(TINGTING_SKILL_VK.keys())

DEFAULT_TINGTING_KEY = "Q"
DEFAULT_TINGTING_RED_KEY = "左键"
DEFAULT_TINGTING_BLUE_KEY = "R"
DEFAULT_TINGTING_SELECT_WINDOW = 4.0
DEFAULT_TINGTING_COOLDOWN = 6.0

TINGTING_CHOICE_VK = {
    "左键": (VK_LBUTTON,),
    "R": (0x52,),
    "右键": (VK_RBUTTON,),
    "右键或R": (VK_RBUTTON, 0x52),
    "E": (0x45,),
    "F": (0x46,),
    "Mouse4": (0x05,),
    "Mouse5": (0x06,),
}
TINGTING_CHOICE_KEYS = tuple(TINGTING_CHOICE_VK.keys())


def _short_choice_label(key_name: str, fallback: str) -> str:
    short = {
        "左键": "左",
        "右键": "右",
        "右键或R": "右/R",
    }
    return short.get(str(key_name or ""), str(key_name or fallback))


def _clamp_float(value, lo: float, hi: float, fallback: float) -> float:
    if isinstance(value, bool):
        return fallback
    try:
        num = float(value)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(num):
        return fallback
    return max(lo, min(hi, num))


class TingtingTracker:
    """Tracks martial skill cast -> LMB (red) / RMB (blue) selection."""

    def __init__(
        self,
        select_window: float = DEFAULT_TINGTING_SELECT_WINDOW,
        cooldown: float = DEFAULT_TINGTING_COOLDOWN,
    ):
        self._lock = threading.Lock()
        self.select_window = _clamp_float(select_window, 0.5, 15.0, DEFAULT_TINGTING_SELECT_WINDOW)
        self.cooldown = _clamp_float(cooldown, 0.0, 60.0, DEFAULT_TINGTING_COOLDOWN)
        self.last_color: str | None = None
        self.waiting: bool = False
        self.cast_at: float | None = None
        self.wait_until: float | None = None
        self.cooldown_until: float = 0.0
        self.count: int = 0
        self.updated_at: float | None = None

    def configure(self, select_window=None, cooldown=None) -> None:
        with self._lock:
            if select_window is not None:
                self.select_window = _clamp_float(
                    select_window, 0.5, 15.0, self.select_window
                )
            if cooldown is not None:
                self.cooldown = _clamp_float(cooldown, 0.0, 60.0, self.cooldown)
                if self.cooldown <= 0.0:
                    self.cooldown_until = 0.0

    def reset(self) -> dict:
        with self._lock:
            self.last_color = None
            self.waiting = False
            self.cast_at = None
            self.wait_until = None
            self.cooldown_until = 0.0
            self.count = 0
            self.updated_at = None
            return self._snapshot_locked(0.0)

    def _expire_wait_locked(self, now: float) -> bool:
        if self.waiting and self.wait_until is not None and now >= self.wait_until:
            self.waiting = False
            self.cast_at = None
            self.wait_until = None
            return True
        return False

    def _on_skill_press_locked(self, now: float) -> bool:
        self._expire_wait_locked(now)
        if self.waiting:
            # Ignore duplicate skill key mashes while already waiting for color choice.
            return False
        if self.cooldown > 0.0 and now < self.cooldown_until:
            return False
        self.waiting = True
        self.cast_at = now
        self.wait_until = now + self.select_window
        self.updated_at = now
        return True

    def _on_mouse_choice_locked(self, color: str, now: float) -> bool:
        if color not in ("red", "blue"):
            raise ValueError(f"Unsupported TingTing color: {color}")
        self._expire_wait_locked(now)
        if not self.waiting:
            return False
        cast_at = self.cast_at if self.cast_at is not None else now
        self.last_color = color
        self.count += 1
        self.waiting = False
        self.cast_at = None
        self.wait_until = None
        self.cooldown_until = (cast_at + self.cooldown) if self.cooldown > 0.0 else 0.0
        self.updated_at = now
        return True

    def _snapshot_locked(self, now: float) -> dict:
        self._expire_wait_locked(now)
        wait_remaining = (
            max(0.0, self.wait_until - now)
            if self.waiting and self.wait_until is not None
            else None
        )
        cooldown_remaining = (
            max(0.0, self.cooldown_until - now)
            if self.cooldown > 0.0 and self.cooldown_until > now
            else 0.0
        )
        return {
            "last_color": self.last_color,
            "waiting": self.waiting,
            "wait_remaining": wait_remaining,
            "cooldown_remaining": cooldown_remaining,
            "count": self.count,
            "updated_at": self.updated_at,
        }

    def tick(self, now: float) -> bool:
        with self._lock:
            return self._expire_wait_locked(now)

    def on_skill_press(self, now: float) -> bool:
        with self._lock:
            return self._on_skill_press_locked(now)

    def on_mouse_choice(self, color: str, now: float) -> bool:
        with self._lock:
            return self._on_mouse_choice_locked(color, now)

    def step_keys(
        self,
        now: float,
        skill_edge: bool,
        lmb_edge: bool,
        rmb_edge: bool,
    ) -> tuple[bool, dict]:
        """Process one rising-edge poll tick atomically and return (changed, snapshot)."""
        with self._lock:
            changed = self._expire_wait_locked(now)
            if skill_edge and not self.waiting:
                if self._on_skill_press_locked(now):
                    changed = True
                # Never consume a mouse click on the exact same poll as skill activation.
                return changed, self._snapshot_locked(now)
            if self.waiting:
                if lmb_edge and not rmb_edge:
                    if self._on_mouse_choice_locked("red", now):
                        changed = True
                elif rmb_edge and not lmb_edge:
                    if self._on_mouse_choice_locked("blue", now):
                        changed = True
            return changed, self._snapshot_locked(now)

    def snapshot(self, now: float) -> dict:
        with self._lock:
            return self._snapshot_locked(now)


def format_tingting_badge(
    state: dict | None,
    skill_key: str = DEFAULT_TINGTING_KEY,
    preview: bool = False,
    red_key: str = DEFAULT_TINGTING_RED_KEY,
    blue_key: str = DEFAULT_TINGTING_BLUE_KEY,
    weapon: str | None = None,
) -> dict:
    """Format overlay badge appearance and status summary for TingTing."""
    state = state or {}
    key = str(skill_key or DEFAULT_TINGTING_KEY)
    red_label = _short_choice_label(red_key, "左")
    blue_label = _short_choice_label(blue_key, "R")
    pair_hint = f"{red_label}红 / {blue_label}蓝"
    last_color = state.get("last_color")
    waiting = bool(state.get("waiting", False))
    wait_rem = state.get("wait_remaining")
    cd_rem = float(state.get("cooldown_remaining") or 0.0)

    if preview and last_color is None and not waiting:
        return {
            "title": "上次：红",
            "subtitle": f"预览拖动｜请点「开始监测」({key}→{pair_hint})",
            "bg": "#b91c1c",
            "border": "#fca5a5",
            "fg": "#ffffff",
            "sub_fg": "#fee2e2",
            "summary": "预览中（拖好位置后请点「开始监测」）",
        }

    if last_color == "red":
        title = "上次：红"
        bg = "#b91c1c"
        border = "#fca5a5"
        sub_fg = "#fee2e2"
        base_summary = "上次：红"
    elif last_color == "blue":
        title = "上次：蓝"
        bg = "#1d4ed8"
        border = "#93c5fd"
        sub_fg = "#dbeafe"
        base_summary = "上次：蓝"
    else:
        title = "上次：无"
        bg = "#1e242c"
        border = "#64748b"
        sub_fg = "#cbd5e1"
        base_summary = "未记录"

    weapon_prefix = ""
    if weapon == "choice":
        weapon_prefix = "抉择枪｜"
    elif weapon == "block":
        weapon_prefix = "格挡枪｜"

    if waiting:
        rem_text = f" ({float(wait_rem):.1f}s)" if wait_rem is not None else ""
        subtitle = f"▶ 选色中：{pair_hint}{rem_text}"
        border = "#facc15"
        sub_fg = "#fef08a"
        summary = f"{base_summary}｜选色中（{pair_hint}{rem_text}）"
    elif cd_rem > 0.05:
        subtitle = f"{weapon_prefix}冷却保护 {cd_rem:.1f}s｜{pair_hint}"
        summary = f"{base_summary}｜冷却保护 {cd_rem:.1f}s"
    elif weapon == "block":
        subtitle = f"格挡枪｜按 {key} 不记录"
        summary = f"{base_summary}｜当前：格挡枪"
    else:
        subtitle = f"{weapon_prefix}按 {key} 后 {pair_hint}"
        summary = f"{base_summary}｜当前：抉择枪" if weapon == "choice" else base_summary

    return {
        "title": title,
        "subtitle": subtitle,
        "bg": bg,
        "border": border,
        "fg": "#ffffff",
        "sub_fg": sub_fg,
        "summary": summary,
    }
