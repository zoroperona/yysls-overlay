"""Diamond ink-glyph extraction and fast masked matching for TingTing dual-spear Q slot.

The martial skill (Q) icon in Yanyun is a dark ink silhouette inside a light beige
45-degree diamond with a keycap badge at the bottom tip. Extracting only the inner
diamond (excluding outer scene background and the bottom keycap) and matching with
masked TM_CCOEFF_NORMED makes identification invariant to background changes,
keybind letter, and cooldown darkening while running in < 1 ms per frame.
"""
from __future__ import annotations

from pathlib import Path
import threading

import cv2
import numpy as np
from PIL import Image


CANONICAL_SIZE = 64
DEFAULT_SINGLE_THRESHOLD = 0.68
DEFAULT_DUAL_MIN_SCORE = 0.55
DEFAULT_DUAL_MARGIN = 0.08


def inner_diamond_mask(size: int = CANONICAL_SIZE) -> np.ndarray:
    """Binary mask (0/255 uint8) covering the ink region inside a 45-degree diamond.

    Excludes the outer background/bevel (|dx|+|dy| > 0.78*R), the bottom keycap
    badge (dy > 0.48*R), and the top charge-count diamond badge (dy < -0.44*R).
    """
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    center = (size - 1) / 2.0
    radius = max(1.0, size / 2.0)
    dx = np.abs(xx - center) / radius
    dy_signed = (yy - center) / radius
    dy = np.abs(dy_signed)
    inside = ((dx + dy) <= 0.78) & (dy_signed <= 0.48) & (dy_signed >= -0.44)
    return (inside.astype(np.uint8)) * 255


def _detect_diamond_bounds(rgb: np.ndarray) -> tuple[int, int, int, int]:
    """Locate the parchment diamond bounding box inside a crop; falls back to full crop."""
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    p65 = float(np.percentile(gray, 65))
    thresh = max(85.0, min(170.0, p65 * 0.72))
    bright = (gray >= thresh).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best_box = None
    best_area = 0.0
    total_area = float(h * w)
    for contour in contours:
        x, y, cw, ch = cv2.boundingRect(contour)
        if cw < 12 or ch < 12:
            continue
        aspect = cw / float(ch)
        if not (0.65 <= aspect <= 1.55):
            continue
        box_area = float(cw * ch)
        if box_area < total_area * 0.16:
            continue
        # Reject full-frame bright backgrounds (diamond sits inside the crop with dark corners).
        if cw >= w - 2 and ch >= h - 2:
            continue
        area = cv2.contourArea(contour)
        if area > best_area:
            best_area = area
            best_box = (x, y, cw, ch)

    if best_box is not None:
        x, y, cw, ch = best_box
        side = max(cw, ch)
        cx = x + cw / 2.0
        cy = y + ch / 2.0
        x0 = max(0, int(round(cx - side / 2.0)))
        y0 = max(0, int(round(cy - side / 2.0)))
        x1 = min(w, int(round(cx + side / 2.0)))
        y1 = min(h, int(round(cy + side / 2.0)))
        if x1 - x0 >= 12 and y1 - y0 >= 12:
            return x0, y0, x1, y1

    # Fallback: centered square inside the crop.
    side = min(w, h)
    x0 = (w - side) // 2
    y0 = (h - side) // 2
    return x0, y0, x0 + side, y0 + side


def extract_diamond_template(rgb: np.ndarray, size: int = CANONICAL_SIZE) -> Image.Image:
    """Extract a background-free, keycap-free RGBA grayscale template from a Q icon crop."""
    if rgb.ndim != 3 or min(rgb.shape[:2]) < 12:
        raise ValueError("武学技 Q 截图区域过小，请重新框选")
    x0, y0, x1, y1 = _detect_diamond_bounds(rgb)
    crop = rgb[y0:y1, x0:x1]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    gray_resized = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
    mask = inner_diamond_mask(size)

    inner_vals = gray_resized[mask > 0]
    if inner_vals.size < 20 or float(inner_vals.std()) < 6.0:
        raise ValueError("未能从选区中提取到清晰的武学技图案，请确认框住了 Q 技能图标")

    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = gray_resized
    rgba[..., 1] = gray_resized
    rgba[..., 2] = gray_resized
    rgba[..., 3] = mask
    return Image.fromarray(rgba, mode="RGBA")


def save_diamond_template(rgb: np.ndarray, dest: Path, size: int = CANONICAL_SIZE) -> Image.Image:
    """Extract and persist a cleaned Q-icon template as an RGBA PNG."""
    image = extract_diamond_template(rgb, size=size)
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, format="PNG")
    return image


def load_diamond_template(path: Path, size: int = CANONICAL_SIZE) -> tuple[np.ndarray, np.ndarray]:
    """Load an extracted template PNG (or auto-extract if given a raw opaque screenshot)."""
    with Image.open(path) as raw:
        rgba = np.asarray(raw.convert("RGBA"))
    alpha = rgba[..., 3]
    if int(alpha.min()) == 255:
        # Raw screenshot with opaque background -> extract diamond automatically.
        extracted = np.asarray(extract_diamond_template(rgba[..., :3], size=size))
        gray = extracted[..., 0].copy()
        mask = (extracted[..., 3] >= 128).astype(np.uint8) * 255
        return gray, mask
    gray = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2GRAY)
    mask = (alpha >= 128).astype(np.uint8) * 255
    if gray.shape[:2] != (size, size):
        gray = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
        mask = (cv2.resize(mask, (size, size), interpolation=cv2.INTER_NEAREST) >= 128).astype(np.uint8) * 255
    mask = cv2.bitwise_and(mask, inner_diamond_mask(size))
    if int((mask > 0).sum()) < 20 or float(gray[mask > 0].std()) < 5.0:
        raise ValueError("Q 图标模板无效，请重新采集")
    return gray, mask


class TingtingIconMatcher:
    """Fast masked ZNCC matcher distinguishing Choice Spear Q vs Block Spear Q."""

    def __init__(self, choice_path: Path | None = None, block_path: Path | None = None):
        self._lock = threading.Lock()
        self.choice_tpl: tuple[np.ndarray, np.ndarray] | None = None
        self.block_tpl: tuple[np.ndarray, np.ndarray] | None = None
        self._scaled_cache: dict[tuple[str, int], tuple[np.ndarray, np.ndarray]] = {}
        self.cached_size: int | None = None
        self.reload(choice_path, block_path)

    def reload(self, choice_path: Path | None = None, block_path: Path | None = None) -> None:
        with self._lock:
            self.choice_tpl = None
            self.block_tpl = None
            self._scaled_cache.clear()
            self.cached_size = None
            if choice_path is not None and choice_path.is_file():
                self.choice_tpl = load_diamond_template(choice_path)
            if block_path is not None and block_path.is_file():
                self.block_tpl = load_diamond_template(block_path)

    @property
    def ready(self) -> bool:
        return self.choice_tpl is not None

    @property
    def has_block(self) -> bool:
        return self.block_tpl is not None

    def _get_scaled(self, kind: str, tpl: tuple[np.ndarray, np.ndarray], size: int) -> tuple[np.ndarray, np.ndarray]:
        key = (kind, size)
        cached = self._scaled_cache.get(key)
        if cached is not None:
            return cached
        gray, mask = tpl
        if gray.shape[0] == size:
            pair = (gray, mask)
        else:
            interp = cv2.INTER_AREA if size < gray.shape[0] else cv2.INTER_LINEAR
            g = cv2.resize(gray, (size, size), interpolation=interp)
            m = (cv2.resize(mask, (size, size), interpolation=cv2.INTER_NEAREST) >= 128).astype(np.uint8) * 255
            pair = (g, m)
        self._scaled_cache[key] = pair
        return pair

    def _score_template(
        self,
        gray_roi: np.ndarray,
        kind: str,
        tpl: tuple[np.ndarray, np.ndarray],
        sizes: list[int],
    ) -> tuple[float, int | None]:
        best_score = -1.0
        best_size = None
        h, w = gray_roi.shape[:2]
        for size in sizes:
            if size < 14 or size > h or size > w:
                continue
            g_tpl, m_tpl = self._get_scaled(kind, tpl, size)
            if int((m_tpl > 0).sum()) < 20:
                continue
            res = cv2.matchTemplate(gray_roi, g_tpl, cv2.TM_CCOEFF_NORMED, mask=m_tpl)
            res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
            score = float(res.max())
            if score > best_score:
                best_score = score
                best_size = size
        return best_score, best_size

    def _candidate_sizes(self, roi_min: int, use_cache: bool) -> list[int]:
        if use_cache and self.cached_size is not None and 14 <= self.cached_size <= roi_min:
            lo = max(14, self.cached_size - 2)
            hi = min(roi_min, self.cached_size + 2)
            return list(range(lo, hi + 1, 2))
        lo = max(14, int(round(roi_min * 0.58)))
        hi = min(roi_min, max(lo, roi_min))
        step = max(2, (hi - lo) // 6) if hi > lo else 2
        sizes = list(range(lo, hi + 1, step))
        if hi not in sizes:
            sizes.append(hi)
        return sizes

    def classify(
        self,
        roi_rgb: np.ndarray,
        single_threshold: float = DEFAULT_SINGLE_THRESHOLD,
        dual_min_score: float = DEFAULT_DUAL_MIN_SCORE,
        dual_margin: float = DEFAULT_DUAL_MARGIN,
    ) -> dict:
        with self._lock:
            return self._classify_locked(roi_rgb, single_threshold, dual_min_score, dual_margin)

    def _classify_locked(
        self,
        roi_rgb: np.ndarray,
        single_threshold: float = DEFAULT_SINGLE_THRESHOLD,
        dual_min_score: float = DEFAULT_DUAL_MIN_SCORE,
        dual_margin: float = DEFAULT_DUAL_MARGIN,
    ) -> dict:
        if self.choice_tpl is None:
            return {"weapon": "unconfigured", "choice_score": 0.0, "block_score": None, "size": None}
        if roi_rgb is None or roi_rgb.ndim != 3 or min(roi_rgb.shape[:2]) < 14:
            return {"weapon": "unknown", "choice_score": 0.0, "block_score": None, "size": None}
        gray_roi = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2GRAY)
        if float(gray_roi.std()) < 5.0:
            return {"weapon": "unknown", "choice_score": 0.0, "block_score": None, "size": None}

        roi_min = min(gray_roi.shape[:2])
        sizes = self._candidate_sizes(roi_min, use_cache=True)
        choice_score, best_size = self._score_template(gray_roi, "choice", self.choice_tpl, sizes)
        block_score = None
        if self.block_tpl is not None:
            block_score, block_size = self._score_template(gray_roi, "block", self.block_tpl, sizes)
            if block_score > choice_score and block_size is not None:
                best_size = block_size

        # If cached scale missed (e.g. resolution or ROI changed), run full scale scan once.
        top = max(choice_score, block_score if block_score is not None else -1.0)
        if self.cached_size is not None and top < dual_min_score:
            full_sizes = self._candidate_sizes(roi_min, use_cache=False)
            choice_score, best_size = self._score_template(gray_roi, "choice", self.choice_tpl, full_sizes)
            if self.block_tpl is not None:
                block_score, block_size = self._score_template(gray_roi, "block", self.block_tpl, full_sizes)
                if block_score > choice_score and block_size is not None:
                    best_size = block_size
            top = max(choice_score, block_score if block_score is not None else -1.0)

        if top >= dual_min_score and best_size is not None:
            self.cached_size = best_size

        if self.block_tpl is not None and block_score is not None:
            if choice_score >= dual_min_score and choice_score >= block_score + dual_margin:
                weapon = "choice"
            elif block_score >= dual_min_score and block_score >= choice_score + dual_margin:
                weapon = "block"
            else:
                weapon = "unknown"
        else:
            weapon = "choice" if choice_score >= single_threshold else "block"

        return {
            "weapon": weapon,
            "choice_score": max(0.0, choice_score),
            "block_score": None if block_score is None else max(0.0, block_score),
            "size": best_size,
        }
