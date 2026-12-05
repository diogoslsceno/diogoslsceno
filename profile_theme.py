"""Shared WCAG-checked design tokens and color helpers for profile SVGs.

Single source of truth consumed by both ``scripts/build_svgs.py`` and
``profile_cards.py`` so light/dark cards share one coherent palette.
"""

import re

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

THEMES = {
    "light": {
        "bg": "#f6f8fa",
        "border": "#d0d7de",
        "text": "#24292f",
        "key": "#953800",
        "title": "#953800",
        "value": "#0a3069",
        "icon": "#0a3069",
        "ring": "#953800",
        "add": "#1a7f37",
        "del": "#cf222e",
        "cc": "#57606a",
    },
    "dark": {
        "bg": "#161b22",
        "border": "#30363d",
        "text": "#c9d1d9",
        "key": "#ffa657",
        "title": "#ffa657",
        "value": "#a5d6ff",
        "icon": "#a5d6ff",
        "ring": "#ffa657",
        "add": "#3fb950",
        "del": "#f85149",
        "cc": "#8b949e",
    },
}

DEFAULT_LANGUAGE_COLORS = {
    "Python": "#3572A5",
    "TypeScript": "#3178c6",
    "C": "#555555",
    "JavaScript": "#f1e05a",
    "PHP": "#4F5D95",
    "Java": "#b07219",
    "Shell": "#89e051",
    "CSS": "#663399",
    "SCSS": "#c6538c",
}


def relative_luminance(hex_color):
    """Compute WCAG 2.x relative luminance for a 6-digit hex sRGB color."""
    rgb = [int(hex_color[i : i + 2], 16) / 255.0 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(hex_a, hex_b):
    """Return WCAG contrast ratio (>= 1.0) between two 6-digit hex colors."""
    lum_a = relative_luminance(hex_a)
    lum_b = relative_luminance(hex_b)
    lighter = max(lum_a, lum_b)
    darker = min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def sanitize_hex_color(color, fallback="#858585"):
    """Validate an untrusted #RRGGBB color string, returning fallback otherwise."""
    if isinstance(color, str):
        candidate = color.strip()
        if HEX_COLOR_RE.fullmatch(candidate):
            return candidate
    return fallback


def accessible_swatch_color(hex_color, bg_color, min_ratio=3.0):
    """Adjust swatch lightness cleanly until non-text contrast reaches min_ratio."""
    base = sanitize_hex_color(hex_color)
    if contrast_ratio(base, bg_color) >= min_ratio:
        return base

    rgb = [int(base[i : i + 2], 16) for i in (1, 3, 5)]
    bg_lum = relative_luminance(bg_color)
    target = 255 if bg_lum < 0.5 else 0

    best = base
    for step in range(1, 21):
        t = step / 20.0
        blended = [round(c + (target - c) * t) for c in rgb]
        candidate = f"#{blended[0]:02x}{blended[1]:02x}{blended[2]:02x}"
        if contrast_ratio(candidate, bg_color) >= min_ratio:
            return candidate
        best = candidate
    return best
