# DESIGN.md -- Design Tokens and Visual Standards

All profile SVG cards (`dark_mode.svg`, `light_mode.svg`, `stats_*.svg`, `langs_*.svg`)
consume a single shared palette and WCAG contrast contract defined in
`profile_theme.py`.

## Color Tokens

| Token | Light Mode (`#f6f8fa` bg) | Dark Mode (`#161b22` bg) | Usage |
|---|---|---|---|
| `bg` | `#f6f8fa` | `#161b22` | Card surface background |
| `border` | `#d0d7de` | `#30363d` | 1px hairline border against GitHub canvas |
| `text` | `#24292f` | `#c9d1d9` | Primary body text, ASCII portrait, card labels |
| `key` / `title` / `ring` | `#953800` | `#ffa657` | Neofetch keys, card titles, rank accent |
| `value` / `icon` | `#0a3069` | `#a5d6ff` | Values, numbers, decorative Octicons |
| `cc` | `#57606a` | `#8b949e` | Dot leaders, bullets, separators (>= 4.5:1 AA) |
| `add` / `del` | `#1a7f37` / `#cf222e` | `#3fb950` / `#f85149` | LOC additions and deletions |

## Layout & Accessibility Contracts

- Every generated SVG includes `viewBox`, `role="img"`, `<title>`, and descriptive `aria-label`.
- Decorative elements (the 64-line ASCII art in neofetch cards and Octicon icons in stats cards) carry `aria-hidden="true"`.
- Numeric stat values use right alignment (`text-anchor="end"`) with `font-variant-numeric: tabular-nums`.
- Language swatches are passed through `profile_theme.accessible_swatch_color(..., min_ratio=3.0)` for non-text WCAG contrast.
- Never embed `\u2014` (em-dash) inside SVG templates or generators (enforced by `tests/test_alignment.py`).
