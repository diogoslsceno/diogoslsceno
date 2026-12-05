#!/usr/bin/env python3
"""Regenerate ``dark_mode.svg`` and ``light_mode.svg`` from the data below.

Read ``docs/CONTEXT.md`` before touching this file.

Design goal: every past bug in this project's SVGs (dot-leader padding not
reaching the target width, the header separator line stopping short after the
username changed, the ASCII art overlapping the text column) happened because
someone hand-edited the raw SVG text. This script removes that failure mode:

* Row ids/labels come from ``today.SIMPLE_ROW_SPECS`` (imported, not
  duplicated) so the ids this script writes can never drift from the ids
  ``today.py`` looks for at Action runtime.
* Dot-leader padding is computed by the exact same width-60 algorithm
  ``today.py`` itself uses (``build_dot_leader`` / target width 60), so a
  freshly generated file is already exactly what ``today.align_simple_rows``
  would produce anyway.
* The header/section separator lines are generated to a fixed total visible
  width (``SEPARATOR_TARGET_WIDTH``), not a hardcoded dash count, so renaming
  the header user (``HEADER_USER``) can't leave a short separator again.
* The ASCII art horizontal offset (``ART_X``) is a named constant with the
  measurement that produced it recorded in a comment, not a magic number.

Only edit the data section below, then run:

    python3 scripts/build_svgs.py

from the repository root. It overwrites ``dark_mode.svg`` and
``light_mode.svg``. Run the test suite afterwards
(``python -m unittest discover -s tests -v``) before committing.
"""

import argparse
import html
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import profile_theme  # noqa: E402  (path must be extended first)
import today  # noqa: E402  (path must be extended first)

# --------------------------------------------------------------------------
# DATA -- edit this section only.
# --------------------------------------------------------------------------

# The "user@host" line at the very top of the card.
HEADER_USER = "diogo@diogoslsceno"

# Static values for every row in today.SIMPLE_ROW_SPECS *except* "age_data",
# keyed by the row's value id (the second item of each SIMPLE_ROW_SPECS
# tuple). "age_data" is intentionally excluded: today.py recalculates it
# automatically from BIRTHDAY on every Action run (see CONTEXT.md).
VALUES = {
    "os_value": "Linux (Ubuntu 26.04.1 LTS)",
    "host_value": "None, Inc.",
    "kernel_value": "Student (Diogo Sales UFPA)",
    "ide_value": "Vim 9.2.1302, VS Code 1.145",
    "languages_programming_value": "C, Java, PHP, Python",
    "languages_computer_value": "Linux, Docker, Git, GitHub",
    "languages_real_value": "PT-BR (Native), EN (Intermediate)",
    "hobbies_software_value": "Programming Projects, Learning ML",
    "hobbies_systems_value": "Linux, Windows, System Configuration",
    "hobbies_others_value": "Installing, Testing & Breaking OSes",
    "email_value": "diogoslsceno@gmail.com",
}

# Only used for the very first render, before any Action run has ever
# overwritten "age_data". Keep it roughly correct, but don't stress about
# precision -- the workflow recalculates it from BIRTHDAY the first time it
# runs (push, workflow_dispatch, or the daily cron).
AGE_PLACEHOLDER = "21 years, 9 months, 16 days"

# Explicit y position (px) for every row, keyed by the row's value id from
# today.SIMPLE_ROW_SPECS. Row-to-row spacing in this card is *not* uniform
# (blank spacer rows use the standard 20px step, but the gap before/after a
# section header varies -- 30px before/after "- Contact", 40px from the last
# Contact row to "- GitHub Stats", 20px from that header to its first row).
# That irregularity comes from the original template this project started
# from; it's simplest and least error-prone to keep it as an explicit table
# rather than re-derive it with a generic formula (a generic version of this
# was tried and got the Contact/GitHub Stats gaps wrong -- see git history).
ROW_Y = {
    "os_value": 50,
    "age_data": 70,
    "host_value": 90,
    "kernel_value": 110,
    "ide_value": 130,
    "languages_programming_value": 170,
    "languages_computer_value": 190,
    "languages_real_value": 210,
    "hobbies_software_value": 250,
    "hobbies_systems_value": 270,
    "hobbies_others_value": 290,
    "email_value": 350,
}
BLANK_ROW_Y = {150, 230}  # spacer rows with just a bullet, no key/value
CONTACT_HEADER_Y = 320
STATS_HEADER_Y = 390
STATS_ROW_1_Y = 410
STATS_ROW_2_Y = 430
STATS_ROW_3_Y = 450

# GitHub Stats block: structure is fixed (see CONTEXT.md for why -- today.py
# looks for these exact ids), values are placeholders overwritten by the
# Action on every run.
STATS_PLACEHOLDER_VALUES = {
    "repo_data": "0",
    "contrib_data": "0",
    "star_data": "0",
    "commit_data": "0",
    "follower_data": "0",
    "loc_data": "0",
    "loc_add": "0",
    "loc_del": "0",
}

# ASCII art: 64 rows x 90 columns, in the "&$Xx+;:,." density ramp (darkest
# to lightest: '&' '$' 'X' 'x' '+' ';' ':' ',' '.' ' '). Produced from the
# full-resolution 1117x1117 source portrait (toMe.jpg), segmented to remove
# background and studio shadows and cropped tightly to the subject bounding
# box (934x1028, aspect 0.9086) before area-weighted downsampling, multi-scale
# facial/collar/lapel detail preservation, silhouette feathering on partial
# boundary cells, and moderate Floyd-Steinberg dithering.
ASCII_ART = [
    "                                    .,,,:;:;;;;;;;:,,,.                                   ",
    "                              .,:;;;&&&&&&&&&&&&&&&&&&&;;,.                               ",
    "                           ,:;&&&&&&&&&&&&&&&&&&&&&&&&&&&&&;.                             ",
    "                        ,;&&&&&&&&&&&&&&&&$&&&$$&$&&&&$$&&&&&;,                           ",
    "                      ,;&&&&&&&&&&&&&&&&&&&&$$$&$&&&$$&$$$&&$&&:                          ",
    "                    ,;&&&&&&&&&&&&$&&&&$&$&$$&&&$$$$$$$$$$$$$$$&$,                        ",
    "                  ,&&&&&&&&&&&&&&&&$&&&&$$X$$$$&&$$$X$$&$$$$$$$$&&.                       ",
    "                 :&&&&&&&&&&&&&&$&$&$$$XX&$$&$$$X$&$$$$$$$$&$&&&&&$:                      ",
    "                .&&&&&&&&&&&&&&$&$&$$$&$$$$$$$$$$X$$$$$$&$&$&$$&&&&&.                     ",
    "                ;&&&&&&&&&&&&$$&$$$$$$$$$$$$$$$$&&&&$&&&&&&&&&&&&&&&&,                    ",
    "                ,$&&&&&&&&&&&&$$$&$&&&&$&$$&$&&&$&&&&&&&&&&&&&&&&&&&&X                    ",
    "                .x&&&&&&&&&&&$&&&&&&&&&&&&&$$&&&&&$$$$$$$$$$$&$&$&&&&$:                   ",
    "                .;x$&&&&&&&&&&&$&&$$&$$&&$&&$&&&$$$$$$$$$$$$$X$X$&&&&&$,                  ",
    "                ;+++xxxxXXXXXXxxxXxXx+xXX$$&$&$&&&$&$$$&$XX$$$XX$X&&&&&:                  ",
    "               ,;++;+;++++;+;+;+;++x+XxxXxXX$X$$$$$$&$$$$$$XXXXXX$&$&&&;                  ",
    "               :;+;+;;;;::::::::::;;+++xX$XXXX$$$&$$X$&$XX$XX$X$X$&$&&&;                  ",
    "              .;;;;;:;;:;:::::::::::;;++xXXXX$$&$$$$XXxX$XX$XX$$$$&&&&&;                  ",
    "              ;;;;;:;:;:;;:;:;:::::,,+xXXXXX$$XXX$xxXxXXxXxXXXX$$$&&&&&;                  ",
    "             :;;;;;;:;;;;;;;;;;:::::+xXXXXxX$$XXXxXxXXxXX+XXxXX$$$&&&&&:                  ",
    "            ::;;;;::::;:;;;;;;;:::;++xxxxXXXxxxXxXxxXxXxxXXXXXXX$$&$&&&,                  ",
    "           ,X::::::::::;:::;;::;;++;xXxxXXxxXxxxxxxXX+XxXXXXXXXX$$$&&&&.                  ",
    "           .&;:::::::::::;:;:;;:;;+xxxxXXxxXxxxxxxxX+XXxXXXXXXXX$$$$$&&                   ",
    "            ,$,:::,::::::::;;;;;;;++XxxxxxxxxxXxxXxXxxxxxxXXXXXX$$X$&&;                   ",
    "            .:+:;::,,,,,::::::;:;:;+xxxxxx+XxXxxxxxXxXXxxxxxxxXXXX$$&&,                   ",
    "             .X:x$$XXx+:,,,::::;;;;;;;+xxxxxxxxxxXxxxxxx+xxxxxXXXX$$&;                    ",
    "              ;,,+XX$&&&$+,,,::::;;:;:;;+XxxXxxxXxXXxxXxx+xxxXXXXX$&&:                    ",
    "             ,:;;+x+;::+X$$x;,::;:;:;::::xXxxxxxxxxxxXxxxxxxxXXXXX$&&.                    ",
    "            .:;+xXXXX&x:,:+xXx;;;;;;;;:::;xx+xxxxxxXXXXX$$&XXXX$X$&&:                     ",
    "            ,,;+xxXXxX$&$x+;;+++;;:;:::::+xxXxxXXXXx++:,,:+X&$X$X$&&.                     ",
    "           ,:,:;+xxxx+xxX&&$x+++;;:;;;:::;xxxxXXx+;;::xXXXx:;$XXX$&,                      ",
    "          ::::::;+x+xx;;;+xXxx+++;;;;;:::;xxxXX++;;+x$$XxxXX:+$$&&:                       ",
    "         ;:::::;+;+;+xx+;:;;;;;;;;;;;;;::++xxX+:;;xXX&x+:.+$+,$&&:                        ",
    "        :::::..:+X;:;;;+;;::::::;;;:;;;::xxxX+::;,.X$$X$+,;$+:&&:                         ",
    "        ,;+;;:,..+X:::::::,,:::::::;;;::;xxxX+::::.X$$X$X::x:$&:                          ",
    "          ,$+;:::x&;,,::,:::::;;;;;;;;::++xxX;,:;X+,+$XX;;;:+&;                           ",
    "           ;X$&XXXx;,,,:,::;;;;;;+;;;;::;xxxx;,;;x+:.,+XX;;+x&.                           ",
    "           ;$&&$;::;,,:,:;;;;;;;;;;;;;:;xxxXX;::+,x+,,::;+++x:.                           ",
    "           ,;;x$&Xx:,,::::;;;;;;;;;;;;;+xxXXX+:;x.;;,..;+++xx.&,                          ",
    "            +x+;x&&X:,,::;;;;;;;;;;;;+XxXXXX$+;Xx.,.,:xx+++x; x&;.                        ",
    "            :+xXXxX&x,,:;;;;;;;;;;:;xXxxXXxX$+;XX++xXXx;+++x. ,&&&.                       ",
    "             :;;xx$$&;,::;;;;;;;:;+XxxxXXXXXX+;XxXXXxx;+++x.. ;&&&&.                      ",
    "              ;;;+++x+.::;;;;;;;;xXxxXXXXX$Xx+xXxxxx;;;+++,. .$&&&&&.                     ",
    "             ;,:::;;;+,,;;;;;;;+xxXxXXxXX$Xx++xxXx+;;++++.. ,$&&&&&&;                     ",
    "            ,$..:::;+;+,::;;++xXXXxX$X$$Xx+xx+xx++;;++x;.. ,$&&$$&&&&;                    ",
    "            &&;..;;;+;+;:;;+xxXXXXX$$$Xxxxxxx++++;+++x;.  ;&&&&$$&&&$&;                   ",
    "           :&&&x,:+x+xXx+;xxxXXX$X$XXxxXXXxx+++++++x;.  .+&&&&$$$&&&$$&;.                 ",
    "           &&&&&$XXX&&&&&XXxXX$$$XxxxXxXxxx++++++x;.. . x&&&&$$$$&&&$$&&&.                ",
    "          ,&&&&&&&&&&&&&&&&$XXx+xxxxxxXx++++xxxx;.. . .x&&&&$$$&$&&$$$$&&&,               ",
    "          :&&&$&&&$&&x;:;;;++XX++xxxx++++++xx+:.. .  .X&&&$$$&&$&&&$X$$$$&&:              ",
    "          ;&&$&&$&$&&. .:::+x$&;.:;;;++;+xx;.. .   .x&&&&$$&&$$$&&&$X$$$$$&&:             ",
    "         ,&&&$&$&$&&$..,:,;x&&&x,,:;;;++x;... . ..x&&&&&$&&&&&$$&&$$X$$$$$$&&;            ",
    "         ;&&&$$&$$&&&;.,,.;$&&&X::;;+x+; .     ,x&&&&&&$&&&&$$$&&&$X$$$$$$$$&&;           ",
    "        ,&&&$&$$$&&&&&x ..+&&&&X;;+x+:.   . .:X&&&&$&$&&&&$$$$$&&$$$X$$$$$$$$&&;          ",
    "        ;&&&$$$$$&&&&&$+ .x&&&&$x+;... . . :X&&&&&$$&&&&$$$$$$$$&$$$$$$$$$$$$$&&;         ",
    "       .&&&$&$$$&&&&&&&&.,X&&$+:...   . .;$&&&&&&$$&&&$$$$$$$$$X$$$$X$$$$$$$$$$&&;        ",
    "       :&&&$$$$$&&&&&&&$;:+:....   . . ;$&&&&&&$$$$&&$$$$$$&$$$$X$$$$$$$$$$$$$$$&&;       ",
    "      .&&&$&$$$&&&&&&;.+,. .    . .  :X&&&&$&$$$$$$&$$$$$$$$$$$$$$$$X$$$$$$$$$$$$&&;      ",
    "      :&&&$$$$$&&&&&&&&&x   . .  . .x&&&&$$&$$$$$$&$&$$$&$$$$$$$$X$$$$$$$$$$$$$$$$&&:     ",
    "     ,&&&$&$$$$&&&&&$&&&&:.  . .  ;$&&&$$$$$$$$&&&$$$$$$$$$$$$$$$$X$$$$$$$$$$$$$$$$&&:    ",
    "    ,&&&$$$$$$&&&&&$&&$&&&; .   .x&&&&$$$$$&&&&&&$$$$$$$$$$$$$$X$$XX$$$$$$$$$$$$$$$$&&:   ",
    "   ;&&$$&$$$X$&&&&$$$&&&&&X  . ,X&&&$$$$$$$&$$$$$$$$$$$$$$$$$$$$X$$$X$$$$$$$$X$$$$$$$&&,  ",
    "  ;&&$$$$$$$$&&&&$$$&&&&X+. . ;&&&&$$$$$$$$&$$$$$$$$$$$$$$$$$$$X$X$X$$$$$$$$$$$$$$$$$&&&. ",
    " :&&$$$$$$$$$&&&$$X&&&X:. . .x&&&$$$$$$$$$&&$$$$$$$$$$$$$$$$$$$$$$$$X$$$$$$$$$$$$$$$$$&&; ",
    ",&&&$$$$$$$$$&&$$&$&&x.. . ,X&&&$$$$$$$$XX&$$$$$$$$$$$$$$$$$$$$$X$X$X$X$$$$$$$$$$$$$$$$&&,",
]

# Horizontal offset (px) of the ASCII art from the card's left edge.
# Derivation: the art occupies x=[15, 390) (390 is where the info column's
# "x" attribute starts). Rendering ASCII_ART at x=15 with ART_FONT_SIZE=6.5,
# ART_ROW_HEIGHT=6.0, ART_Y=66 and measuring the actual ink bounding box
# (librsvg + cairo, threshold > 5 on RGB diff from #161b22) gave a rendered
# content width of 351px (x=[15, 365]) and height of 383px (y=[64, 446],
# aspect 0.9164 matching the cropped 934x1028 portrait aspect 0.9086).
# Centering 351px inside the 375px-wide [15, 390) band gives
# (375 - 351) / 2 = 12px margin on each side, i.e. ART_X = 15 + 12 = 27
# (ink spans x=[27, 377], 12px clear of INFO_X=390). If ASCII_ART's
# dimensions change, re-measure -- don't guess.
ART_X = 27
ART_Y = 66
ART_FONT_SIZE = 6.5

# Card geometry. Height must equal the y of the last content row + 20.
CARD_WIDTH = 1015
CARD_HEIGHT = 470
ART_ROW_HEIGHT = 6.0
INFO_X = 390
SEPARATOR_TARGET_WIDTH = 60  # same target width today.py's dot leaders use

THEMES = profile_theme.THEMES

# --------------------------------------------------------------------------
# BUILD LOGIC -- shouldn't normally need to change.
# --------------------------------------------------------------------------


def esc(s):
    return html.escape(s, quote=True)


def separator_line(label_html, label_visible_len, y):
    """A '<label> ----...' line padded to SEPARATOR_TARGET_WIDTH total chars."""
    dashes = SEPARATOR_TARGET_WIDTH - label_visible_len - 1  # -1 for the space
    dashes = max(1, dashes)
    return f'<tspan x="{INFO_X}" y="{y}">{label_html}</tspan> ' + ("-" * dashes)


def emit_row(y, dots_id, value_id, prefix, value_raw):
    assert prefix.startswith(". ") and prefix.endswith(":")
    key_part = prefix[2:-1]
    dots = today.build_dot_leader(
        max(1, SEPARATOR_TARGET_WIDTH - len(prefix) - len(value_raw))
    )
    if "." in key_part:
        k1, k2 = key_part.split(".", 1)
        key_html = f'<tspan class="key">{esc(k1)}</tspan>.<tspan class="key">{esc(k2)}</tspan>'
    else:
        key_html = f'<tspan class="key">{esc(key_part)}</tspan>'
    return (
        f'<tspan x="{INFO_X}" y="{y}" class="cc">. </tspan>{key_html}:'
        f'<tspan class="cc" id="{dots_id}">{esc(dots)}</tspan>'
        f'<tspan class="value" id="{value_id}">{esc(value_raw)}</tspan>'
    )


def build_info_block():
    lines = []
    for dots_id, value_id, prefix in today.SIMPLE_ROW_SPECS:
        y = ROW_Y[value_id]
        value_raw = AGE_PLACEHOLDER if value_id == "age_data" else VALUES[value_id]
        lines.append((y, emit_row(y, dots_id, value_id, prefix, value_raw)))

    for y in BLANK_ROW_Y:
        lines.append((y, f'<tspan x="{INFO_X}" y="{y}" class="cc">. </tspan>'))

    lines.append(
        (CONTACT_HEADER_Y, separator_line("- Contact", len("- Contact"), CONTACT_HEADER_Y))
    )
    lines.sort(key=lambda item: item[0])
    ordered_lines = [line for _y, line in lines]

    # GitHub Stats section: structure copied verbatim from the original
    # template (today.py expects exactly these ids/layout -- see
    # CONTEXT.md). Values are placeholders the Action overwrites.
    ordered_lines.append(
        separator_line("- GitHub Stats", len("- GitHub Stats"), STATS_HEADER_Y)
    )
    v = STATS_PLACEHOLDER_VALUES
    ordered_lines.append(
        f'<tspan x="{INFO_X}" y="{STATS_ROW_1_Y}" class="cc">. </tspan>'
        f'<tspan class="key">Repos</tspan>:<tspan class="cc" id="repo_data_dots"> .... </tspan>'
        f'<tspan class="value" id="repo_data">{v["repo_data"]}</tspan> '
        f'{{<tspan class="key">Contributed</tspan>: <tspan class="value" id="contrib_data">{v["contrib_data"]}</tspan>}}'
        f'<tspan class="cc" id="repo_stats_gap"> |  </tspan>'
        f'<tspan class="key">Stars</tspan>:<tspan class="cc" id="star_data_dots"> ............ </tspan>'
        f'<tspan class="value" id="star_data">{v["star_data"]}</tspan>'
    )
    ordered_lines.append(
        f'<tspan x="{INFO_X}" y="{STATS_ROW_2_Y}" class="cc">. </tspan>'
        f'<tspan class="key">Commits</tspan>:<tspan class="cc" id="commit_data_dots"> ................... </tspan>'
        f'<tspan class="value" id="commit_data">{v["commit_data"]}</tspan>'
        f'<tspan class="cc" id="commit_stats_gap"> |  </tspan>'
        f'<tspan class="key">Followers</tspan>:<tspan class="cc" id="follower_data_dots"> ........ </tspan>'
        f'<tspan class="value" id="follower_data">{v["follower_data"]}</tspan>'
    )
    ordered_lines.append(
        f'<tspan x="{INFO_X}" y="{STATS_ROW_3_Y}" class="cc">. </tspan>'
        f'<tspan class="key">GitHub LOC</tspan>:<tspan class="cc" id="loc_data_dots"> ...................... </tspan>'
        f'<tspan class="value" id="loc_data">{v["loc_data"]}</tspan> ( '
        f'<tspan class="addColor">+</tspan><tspan class="addColor" id="loc_add">{v["loc_add"]}</tspan>, '
        f'<tspan id="loc_del_dots"></tspan><tspan class="delColor">-</tspan>'
        f'<tspan class="delColor" id="loc_del">{v["loc_del"]}</tspan> )'
    )
    return ordered_lines, STATS_ROW_3_Y


def make_svg(theme_name):
    t = THEMES[theme_name]

    header_line = separator_line(esc(HEADER_USER), len(HEADER_USER), 30)
    info_lines, last_y = build_info_block()

    parts = []
    parts.append("<?xml version='1.0' encoding='UTF-8'?>")
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {CARD_WIDTH} {CARD_HEIGHT}" '
        f'font-family="ConsolasFallback,\'JetBrains Mono\',\'DejaVu Sans Mono\',\'Liberation Mono\',Consolas,monospace" '
        f'width="{CARD_WIDTH}px" height="{CARD_HEIGHT}px" font-size="16px" '
        f'role="img" aria-label="Diogo Sales GitHub profile overview">'
    )
    parts.append("<title>Diogo Sales - GitHub Profile</title>")
    parts.append("<style>")
    parts.append("@font-face {")
    parts.append("src: local('Consolas'), local('Consolas Bold');")
    parts.append("font-family: 'ConsolasFallback';")
    parts.append("font-display: swap;")
    parts.append("-webkit-size-adjust: 109%;")
    parts.append("size-adjust: 109%;")
    parts.append("}")
    parts.append(f'.key {{fill: {t["key"]};}}')
    parts.append(f'.value {{fill: {t["value"]};}}')
    parts.append(f'.addColor {{fill: {t["add"]};}}')
    parts.append(f'.delColor {{fill: {t["del"]};}}')
    parts.append(f'.cc {{fill: {t["cc"]};}}')
    parts.append("text, tspan {white-space: pre;}")
    parts.append("</style>")
    parts.append(
        f'<rect x="0.5" y="0.5" width="{CARD_WIDTH - 1}" height="{CARD_HEIGHT - 1}" '
        f'fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1" rx="16"/>'
    )

    parts.append(
        f'<text x="{ART_X}" y="{ART_Y}" font-size="{ART_FONT_SIZE}px" '
        f'fill="{t["text"]}" class="ascii" aria-hidden="true">'
    )
    for i, row in enumerate(ASCII_ART):
        y = ART_Y + i * ART_ROW_HEIGHT
        y_str = f"{y:g}"
        parts.append(f'<tspan x="{ART_X}" y="{y_str}">{esc(row)}</tspan>')
    parts.append("</text>")

    parts.append(f'<text x="{INFO_X}" y="30" fill="{t["text"]}">')
    parts.append(header_line)
    parts.extend(info_lines)
    parts.append("</text>")
    parts.append("</svg>")

    art_bottom = ART_Y + (len(ASCII_ART) - 1) * ART_ROW_HEIGHT
    if abs(art_bottom - last_y) > ART_ROW_HEIGHT:
        print(
            f"warning: ASCII art bottom (y={art_bottom}) and info block "
            f"bottom (y={last_y}) differ by more than one row -- "
            "see CONTEXT.md rule 5.",
            file=sys.stderr,
        )

    return "\n".join(parts) + "\n"


def _read_existing_dynamic_values(svg_path):
    """Read current dynamic values from an existing SVG so rebuilds don't zero them out."""
    if not svg_path.exists():
        return None
    try:
        root = today.parse(svg_path).getroot()
        return {
            "age_data": today.svg_visible_text(today.require_svg_element(root, "age_data")),
            "commit_data": today.svg_visible_text(today.require_svg_element(root, "commit_data")),
            "star_data": today.svg_visible_text(today.require_svg_element(root, "star_data")),
            "repo_data": today.svg_visible_text(today.require_svg_element(root, "repo_data")),
            "contrib_data": today.svg_visible_text(today.require_svg_element(root, "contrib_data")),
            "follower_data": today.svg_visible_text(today.require_svg_element(root, "follower_data")),
            "loc_data": [
                today.svg_visible_text(today.require_svg_element(root, "loc_add")),
                today.svg_visible_text(today.require_svg_element(root, "loc_del")),
                today.svg_visible_text(today.require_svg_element(root, "loc_data")),
            ],
        }
    except Exception as exc:
        print(f"warning: could not preserve dynamic stats from {svg_path}: {exc}", file=sys.stderr)
        return None


_DYNAMIC_IDS = {
    "age_data", "age_data_dots",
    "repo_data", "repo_data_dots", "contrib_data",
    "star_data", "star_data_dots", "repo_stats_gap",
    "commit_data", "commit_data_dots",
    "follower_data", "follower_data_dots", "commit_stats_gap",
    "loc_data", "loc_data_dots", "loc_add", "loc_del", "loc_del_dots",
}


def _normalized_static_svg(svg_text):
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(svg_text.encode("utf-8"), parser)
    for el in root.iter():
        if el.get("id") in _DYNAMIC_IDS:
            el.text = ""
    return re.sub(r"\s+", " ", etree.tostring(root, encoding="unicode")).strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or verify dark_mode.svg and light_mode.svg.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify committed SVGs match build_svgs.py without modifying files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate SVGs in memory without writing files.",
    )
    parser.add_argument(
        "--theme",
        choices=("all", "light", "dark"),
        default="all",
        help="Theme variant to build or verify.",
    )
    args = parser.parse_args(argv)

    repo_root = pathlib.Path(__file__).resolve().parent.parent
    selected_themes = ("light", "dark") if args.theme == "all" else (args.theme,)
    for theme in selected_themes:
        out_path = repo_root / f"{theme}_mode.svg"
        generated = make_svg(theme)
        if args.check:
            committed = out_path.read_text(encoding="utf-8")
            if _normalized_static_svg(committed) != _normalized_static_svg(generated):
                print(
                    f"error: {out_path.name} drifted from scripts/build_svgs.py. Run: python3 scripts/build_svgs.py",
                    file=sys.stderr,
                )
                return 1
            print(f"ok: {out_path.name}")
            continue
        if args.dry_run:
            print(f"dry-run: rendered {out_path.name} ({len(generated)} bytes)")
            continue
        existing = _read_existing_dynamic_values(out_path)
        out_path.write_text(generated, encoding="utf-8")
        if existing is not None:
            today.svg_overwrite(out_path, **existing)
        print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
