"""Generate GitHub Stats and Most Used Languages SVG cards locally.

Replaces external hosted SVG dependencies with deterministic, WCAG-checked
theme-matched SVGs generated directly inside the repository. Private
repository data is aggregated in memory only and never persisted to disk.
"""

import html
import math
from pathlib import Path

import profile_theme
import today

STATS_WIDTH = 490
STATS_HEIGHT = 140
LANGS_WIDTH = 330
LANGS_HEIGHT = 140

HIDDEN_LANGUAGES = frozenset({"jupyter notebook", "html"})

CARD_THEMES = {
    theme_name: {
        "bg": tokens["bg"],
        "border": tokens["border"],
        "title": tokens["title"],
        "icon": tokens["icon"],
        "text": tokens["text"],
        "value": tokens["value"],
        "ring": tokens["ring"],
    }
    for theme_name, tokens in profile_theme.THEMES.items()
}

DEFAULT_LANGUAGE_COLORS = profile_theme.DEFAULT_LANGUAGE_COLORS

# 16x16 Octicon paths matching the four GitHub Stats rows.
ICON_PATHS = {
    "commits": (
        "M1.643 3.143.427 1.927A.25.25 0 0 0 0 2.104V5.75c0 .138.112.25.25.25h3.646"
        "a.25.25 0 0 0 .177-.427L2.715 4.215a6.5 6.5 0 1 1-1.18 4.458.75.75 0 1 0"
        "-1.493.154 8.001 8.001 0 1 0 1.6-5.684ZM7.75 4a.75.75 0 0 1 .75.75v2.992"
        "l2.028.812a.75.75 0 0 1-.557 1.392l-2.5-1A.751.751 0 0 1 7 8.25v-3.5"
        "A.75.75 0 0 1 7.75 4Z"
    ),
    "prs": (
        "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372"
        "A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5"
        "h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1"
        "h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354Z"
        "M3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5"
        ".75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z"
    ),
    "issues": (
        "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z M8 0a8 8 0 1 1 0 16A8 8 0 0 1 "
        "8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z"
    ),
    "contributed": (
        "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1"
        "-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1"
        "-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708"
        "A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 "
        ".25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7"
        "a.25.25 0 0 1-.4-.2Z"
    ),
}


def format_compact_stat(value):
    """Format an integer for the stats card (e.g. 1500 -> '1.5k')."""
    return today.format_compact_number(value, suffix_k="k", million_decimals=1, k_decimals=1)


def calculate_rank(commits, prs, issues, reviews, stars, followers):
    """Return (grade, percentile) using github-readme-stats's rank curve."""

    def exp_cdf(x):
        return 1.0 - (2.0 ** (-x))

    def log_cdf(x):
        return x / (1.0 + x)

    weights = (
        (2.0, exp_cdf(commits / 250.0)),
        (3.0, exp_cdf(prs / 50.0)),
        (1.0, exp_cdf(issues / 25.0)),
        (1.0, exp_cdf(reviews / 2.0)),
        (4.0, log_cdf(stars / 50.0)),
        (1.0, log_cdf(followers / 10.0)),
    )
    total_weight = sum(w for w, _ in weights)
    rank = 1.0 - sum(w * score for w, score in weights) / total_weight
    percentile = max(0.0, min(100.0, rank * 100.0))

    thresholds = (1.0, 12.5, 25.0, 37.5, 50.0, 62.5, 75.0, 87.5, 100.0)
    levels = ("S+", "S", "A+", "A", "A-", "B+", "B", "B-", "C")
    for threshold, level in zip(thresholds, levels):
        if percentile <= threshold:
            return level, percentile
    return "C", percentile


def _allocate_percentages(items):
    """Allocate rounded 2-decimal percentages summing exactly to 100.00 using Hamilton method."""
    total = sum(size for _, size in items)
    if total <= 0:
        return [0.0 for _ in items]

    raw_basis_points = [(size * 10_000.0) / total for _, size in items]
    floored = [math.floor(val) for val in raw_basis_points]
    remainder = 10_000 - sum(floored)

    order = sorted(
        range(len(items)),
        key=lambda i: (-(raw_basis_points[i] - floored[i]), i),
    )
    for idx in order[:remainder]:
        floored[idx] += 1
    return [bp / 100.0 for bp in floored]


def fetch_card_stats(username, hidden_languages=HIDDEN_LANGUAGES, followers_total=None):
    """Fetch activity metrics and aggregated non-fork language byte totals via GraphQL."""
    summary_query = """
    query ($login: String!) {
        user(login: $login) {
            contributionsCollection {
                totalCommitContributions
                restrictedContributionsCount
                totalPullRequestReviewContributions
                totalRepositoriesWithContributedCommits
            }
            pullRequests {
                totalCount
            }
            issues {
                totalCount
            }
            followers {
                totalCount
            }
        }
    }"""
    summary_data = today.graphql_request(
        "fetch_card_stats_summary", summary_query, {"login": username}
    )
    user = summary_data.get("user") if isinstance(summary_data, dict) else None
    if user is None:
        raise RuntimeError(f"fetch_card_stats: GitHub user '{username}' not found or inaccessible.")
    contrib = user["contributionsCollection"]

    repos_query = """
    query ($login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
                nodes {
                    stargazerCount
                    languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                        edges {
                            size
                            node {
                                name
                                color
                            }
                        }
                    }
                }
                pageInfo {
                    hasNextPage
                    endCursor
                }
            }
        }
    }"""

    lang_totals = {}
    lang_colors = {}
    total_stars = 0
    cursor = None
    while True:
        repo_data = today.graphql_request(
            "fetch_card_stats_repos",
            repos_query,
            {"login": username, "cursor": cursor},
        )
        repo_user = repo_data.get("user") if isinstance(repo_data, dict) else None
        if repo_user is None:
            raise RuntimeError(f"fetch_card_stats_repos: user '{username}' inaccessible.")
        repos_conn = repo_user["repositories"]
        for repo in repos_conn["nodes"]:
            total_stars += int(repo.get("stargazerCount") or 0)
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                if name.casefold() in hidden_languages:
                    continue
                size = int(edge["size"])
                lang_totals[name] = lang_totals.get(name, 0) + size
                if name not in lang_colors:
                    raw_color = edge["node"].get("color")
                    fallback_color = DEFAULT_LANGUAGE_COLORS.get(name, "#858585")
                    lang_colors[name] = profile_theme.sanitize_hex_color(
                        raw_color, fallback=fallback_color
                    )

        if not repos_conn["pageInfo"]["hasNextPage"]:
            break
        cursor = repos_conn["pageInfo"]["endCursor"]

    commits_last_year = int(contrib["totalCommitContributions"]) + int(
        contrib["restrictedContributionsCount"]
    )
    prs_total = int(user["pullRequests"]["totalCount"])
    issues_total = int(user["issues"]["totalCount"])
    contributed_to = int(contrib["totalRepositoriesWithContributedCommits"])
    reviews_total = int(contrib["totalPullRequestReviewContributions"])
    resolved_followers = (
        int(user["followers"]["totalCount"])
        if followers_total is None
        else int(followers_total)
    )

    top_languages = sorted(lang_totals.items(), key=lambda item: (-item[1], item[0]))[:4]
    pcts = _allocate_percentages(top_languages)
    languages = [
        {
            "name": name,
            "size": size,
            "pct": pct,
            "color": lang_colors.get(name, "#858585"),
        }
        for (name, size), pct in zip(top_languages, pcts)
    ]

    return {
        "commits": commits_last_year,
        "prs": prs_total,
        "issues": issues_total,
        "contributed_to": contributed_to,
        "reviews": reviews_total,
        "stars": total_stars,
        "followers": resolved_followers,
        "languages": languages,
    }


def render_stats_svg(theme_name, stats):
    """Render the 490x140 GitHub Stats card matching the repository theme."""
    t = CARD_THEMES[theme_name]
    grade, percentile = calculate_rank(
        stats["commits"],
        stats["prs"],
        stats["issues"],
        stats["reviews"],
        stats["stars"],
        stats["followers"],
    )
    radius = 40.0
    circumference = 2.0 * math.pi * radius
    progress = max(0.05, min(1.0, (100.0 - percentile) / 100.0))
    dash_offset = circumference * (1.0 - progress)

    rows = [
        ("commits", "Total Commits (last year):", format_compact_stat(stats["commits"])),
        ("prs", "Total PRs:", format_compact_stat(stats["prs"])),
        ("issues", "Total Issues:", format_compact_stat(stats["issues"])),
        ("contributed", "Contributed to (last year):", format_compact_stat(stats["contributed_to"])),
    ]

    row_parts = []
    for idx, (icon_key, label, value) in enumerate(rows):
        y = 21 + idx * 25
        row_parts.append(
            f'  <g transform="translate(25, {y})">\n'
            f'    <svg x="0" y="0" width="16" height="16" viewBox="0 0 16 16" '
            f'fill="{t["icon"]}" aria-hidden="true">'
            f'<path d="{ICON_PATHS[icon_key]}"/></svg>\n'
            f'    <text x="25" y="12.5" class="stat-label">{html.escape(label)}</text>\n'
            f'    <text x="290" y="12.5" text-anchor="end" class="stat-value">'
            f'{html.escape(value)}</text>\n'
            f'  </g>'
        )

    summary_text = ", ".join(f"{label} {val}" for _, label, val in rows)
    aria = f"GitHub Stats, Rank: {grade} ({summary_text})"

    return (
        f'<svg width="{STATS_WIDTH}" height="{STATS_HEIGHT}" '
        f'viewBox="0 0 {STATS_WIDTH} {STATS_HEIGHT}" '
        f'fill="none" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="{html.escape(aria, quote=True)}">\n'
        f'  <title>{html.escape(aria)}</title>\n'
        f'  <style>\n'
        f'    .stat-label {{ font: 600 14px "Segoe UI", Ubuntu, "Helvetica Neue", Sans-Serif; fill: {t["text"]}; }}\n'
        f'    .stat-value {{ font: 700 14px "Segoe UI", Ubuntu, "Helvetica Neue", Sans-Serif; font-variant-numeric: tabular-nums; fill: {t["value"]}; }}\n'
        f'    .rank-text {{ font: 700 24px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["text"]}; }}\n'
        f'  </style>\n'
        f'  <rect x="0.5" y="0.5" width="{STATS_WIDTH - 1}" height="{STATS_HEIGHT - 1}" rx="16" '
        f'fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>\n'
        + "\n".join(row_parts)
        + "\n"
        f'  <g transform="translate(415, 70)">\n'
        f'    <circle cx="0" cy="0" r="{radius:g}" fill="none" stroke="{t["ring"]}" '
        f'stroke-width="6" opacity="0.32"/>\n'
        f'    <circle cx="0" cy="0" r="{radius:g}" fill="none" stroke="{t["ring"]}" '
        f'stroke-width="6" stroke-linecap="round" stroke-dasharray="{circumference:.4f}" '
        f'stroke-dashoffset="{dash_offset:.4f}" transform="rotate(-90)"/>\n'
        f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central" '
        f'class="rank-text">{html.escape(grade)}</text>\n'
        f'  </g>\n'
        f'</svg>\n'
    )


def render_langs_svg(theme_name, languages):
    """Render the 330x140 Most Used Languages compact card matching the repository theme."""
    t = CARD_THEMES[theme_name]
    bar_x = 25.0
    bar_y = 48.0
    bar_w = 280.0
    bar_h = 8.0
    clip_id = f"lang-bar-clip-{theme_name}"

    bar_segments = []
    cur_x = bar_x
    for idx, lang in enumerate(languages):
        seg_w = (
            (bar_w - (cur_x - bar_x))
            if idx == len(languages) - 1
            else (bar_w * lang["pct"] / 100.0)
        )
        swatch_color = profile_theme.accessible_swatch_color(
            lang["color"], t["bg"], min_ratio=3.0
        )
        bar_segments.append(
            f'    <rect x="{cur_x:.2f}" y="{bar_y:g}" width="{max(0.0, seg_w):.2f}" '
            f'height="{bar_h:g}" fill="{html.escape(swatch_color, quote=True)}" '
            f'stroke="{t["bg"]}" stroke-width="0.75"/>'
        )
        cur_x += seg_w

    legend_parts = []
    aria_items = []
    for idx, lang in enumerate(languages[:4]):
        col = idx % 2
        row = idx // 2
        x = 25 + col * 150
        y = 78 + row * 25
        label = f'{lang["name"]} {lang["pct"]:.2f}%'
        aria_items.append(label)
        swatch_color = profile_theme.accessible_swatch_color(
            lang["color"], t["bg"], min_ratio=3.0
        )
        legend_parts.append(
            f'  <g transform="translate({x}, {y})">\n'
            f'    <circle cx="5" cy="6" r="5" fill="{html.escape(swatch_color, quote=True)}"/>\n'
            f'    <text x="15" y="10" class="lang-name">{html.escape(label)}</text>\n'
            f'  </g>'
        )

    aria = (
        f"Most Used Languages: {', '.join(aria_items)}"
        if aria_items
        else "Most Used Languages: no language data"
    )

    return (
        f'<svg width="{LANGS_WIDTH}" height="{LANGS_HEIGHT}" '
        f'viewBox="0 0 {LANGS_WIDTH} {LANGS_HEIGHT}" '
        f'fill="none" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="{html.escape(aria, quote=True)}">\n'
        f'  <title>{html.escape(aria)}</title>\n'
        f'  <style>\n'
        f'    .header {{ font: 600 18px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["title"]}; }}\n'
        f'    .lang-name {{ font: 400 12px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["text"]}; }}\n'
        f'  </style>\n'
        f'  <rect x="0.5" y="0.5" width="{LANGS_WIDTH - 1}" height="{LANGS_HEIGHT - 1}" rx="16" '
        f'fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>\n'
        f'  <text x="25" y="34" class="header">Most Used Languages</text>\n'
        f'  <defs>\n'
        f'    <clipPath id="{clip_id}">\n'
        f'      <rect x="{bar_x:g}" y="{bar_y:g}" width="{bar_w:g}" height="{bar_h:g}" rx="4"/>\n'
        f'    </clipPath>\n'
        f'  </defs>\n'
        f'  <g clip-path="url(#{clip_id})">\n'
        + "\n".join(bar_segments)
        + "\n"
        f'  </g>\n'
        + "\n".join(legend_parts)
        + "\n"
        f'</svg>\n'
    )


def write_cards(stats, base_dir=None):
    """Write stats_{dark,light}.svg and langs_{dark,light}.svg in base_dir."""
    out_dir = Path(".") if base_dir is None else Path(base_dir)
    written = []
    for theme in ("light", "dark"):
        stats_path = out_dir / f"stats_{theme}.svg"
        langs_path = out_dir / f"langs_{theme}.svg"
        stats_path.write_text(render_stats_svg(theme, stats), encoding="utf-8")
        langs_path.write_text(render_langs_svg(theme, stats["languages"]), encoding="utf-8")
        written.extend([stats_path, langs_path])
    return written


def update_extra_cards(followers_total=None):
    """Fetch current stats/languages for today.USER_NAME and write all 4 extra SVGs."""
    stats = fetch_card_stats(today.USER_NAME, followers_total=followers_total)
    return write_cards(stats)
