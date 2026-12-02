"""Generate GitHub Stats and Most Used Languages SVG cards locally.

Replaces external hosted SVG dependencies (such as github-readme-stats.vercel.app)
with deterministic, theme-matched SVGs generated right inside the repository.
Private repository data is aggregated in memory only and never persisted to disk.
"""

import html
import math
from pathlib import Path

import today

STATS_WIDTH = 467
STATS_HEIGHT = 140
LANGS_WIDTH = 300
LANGS_HEIGHT = 140

HIDDEN_LANGUAGES = frozenset({"jupyter notebook", "html"})

CARD_THEMES = {
    "light": {
        "bg": "#f6f8fa",
        "title": "#953800",
        "icon": "#0a3069",
        "text": "#24292f",
        "ring": "#953800",
    },
    "dark": {
        "bg": "#161b22",
        "title": "#ffa657",
        "icon": "#a5d6ff",
        "text": "#c9d1d9",
        "ring": "#ffa657",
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
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}".rstrip("0").rstrip(".") + "k"
    return str(value)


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


def fetch_card_stats(username, hidden_languages=HIDDEN_LANGUAGES):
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
    user = summary_data["user"]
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
        repos_conn = repo_data["user"]["repositories"]
        for repo in repos_conn["nodes"]:
            total_stars += int(repo.get("stargazerCount") or 0)
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                if name.casefold() in hidden_languages:
                    continue
                size = int(edge["size"])
                lang_totals[name] = lang_totals.get(name, 0) + size
                if name not in lang_colors:
                    lang_colors[name] = edge["node"].get("color") or DEFAULT_LANGUAGE_COLORS.get(name, "#858585")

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
    followers_total = int(user["followers"]["totalCount"])

    top_languages = sorted(lang_totals.items(), key=lambda item: (-item[1], item[0]))[:4]
    total_lang_bytes = sum(size for _, size in top_languages)
    languages = [
        {
            "name": name,
            "size": size,
            "pct": (100.0 * size / total_lang_bytes) if total_lang_bytes > 0 else 0.0,
            "color": lang_colors.get(name, "#858585"),
        }
        for name, size in top_languages
    ]

    return {
        "commits": commits_last_year,
        "prs": prs_total,
        "issues": issues_total,
        "contributed_to": contributed_to,
        "reviews": reviews_total,
        "stars": total_stars,
        "followers": followers_total,
        "languages": languages,
    }


def render_stats_svg(theme_name, stats):
    """Render the 467x140 GitHub Stats card matching the repository theme."""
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
            f'    <svg x="0" y="0" width="16" height="16" viewBox="0 0 16 16" fill="{t["icon"]}">'
            f'<path d="{ICON_PATHS[icon_key]}"/></svg>\n'
            f'    <text x="25" y="12.5" class="stat bold">{html.escape(label)}</text>\n'
            f'    <text x="220" y="12.5" class="stat bold">{html.escape(value)}</text>\n'
            f'  </g>'
        )

    return (
        f'<svg width="{STATS_WIDTH}" height="{STATS_HEIGHT}" viewBox="0 0 {STATS_WIDTH} {STATS_HEIGHT}" '
        f'fill="none" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="GitHub Stats, Rank: {html.escape(grade)}">\n'
        f'  <style>\n'
        f'    .stat {{ font: 600 14px "Segoe UI", Ubuntu, "Helvetica Neue", Sans-Serif; fill: {t["text"]}; }}\n'
        f'    .bold {{ font-weight: 700; }}\n'
        f'    .rank-text {{ font: 800 24px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["text"]}; }}\n'
        f'  </style>\n'
        f'  <rect width="{STATS_WIDTH}" height="{STATS_HEIGHT}" rx="15" fill="{t["bg"]}"/>\n'
        + "\n".join(row_parts)
        + "\n"
        f'  <g transform="translate(390, 70)">\n'
        f'    <circle cx="0" cy="0" r="{radius:g}" fill="none" stroke="{t["ring"]}" '
        f'stroke-width="6" opacity="0.2"/>\n'
        f'    <circle cx="0" cy="0" r="{radius:g}" fill="none" stroke="{t["ring"]}" '
        f'stroke-width="6" stroke-linecap="round" stroke-dasharray="{circumference:.4f}" '
        f'stroke-dashoffset="{dash_offset:.4f}" transform="rotate(-90)"/>\n'
        f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central" '
        f'class="rank-text">{html.escape(grade)}</text>\n'
        f'  </g>\n'
        f'</svg>\n'
    )


def render_langs_svg(theme_name, languages):
    """Render the 300x140 Most Used Languages compact card matching the repository theme."""
    t = CARD_THEMES[theme_name]
    bar_x = 25.0
    bar_y = 48.0
    bar_w = 250.0
    bar_h = 8.0

    bar_segments = []
    cur_x = bar_x
    for idx, lang in enumerate(languages):
        seg_w = (bar_w - (cur_x - bar_x)) if idx == len(languages) - 1 else (bar_w * lang["pct"] / 100.0)
        bar_segments.append(
            f'    <rect x="{cur_x:.2f}" y="{bar_y:g}" width="{max(0.0, seg_w):.2f}" '
            f'height="{bar_h:g}" fill="{html.escape(lang["color"])}"/>'
        )
        cur_x += seg_w

    legend_parts = []
    for idx, lang in enumerate(languages[:4]):
        col = idx % 2
        row = idx // 2
        x = 25 + col * 135
        y = 78 + row * 25
        label = f'{lang["name"]} {lang["pct"]:.2f}%'
        legend_parts.append(
            f'  <g transform="translate({x}, {y})">\n'
            f'    <circle cx="5" cy="6" r="5" fill="{html.escape(lang["color"])}"/>\n'
            f'    <text x="15" y="10" class="lang-name">{html.escape(label)}</text>\n'
            f'  </g>'
        )

    return (
        f'<svg width="{LANGS_WIDTH}" height="{LANGS_HEIGHT}" viewBox="0 0 {LANGS_WIDTH} {LANGS_HEIGHT}" '
        f'fill="none" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="Most Used Languages">\n'
        f'  <style>\n'
        f'    .header {{ font: 600 18px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["title"]}; }}\n'
        f'    .lang-name {{ font: 400 11px "Segoe UI", Ubuntu, Sans-Serif; fill: {t["text"]}; }}\n'
        f'  </style>\n'
        f'  <rect width="{LANGS_WIDTH}" height="{LANGS_HEIGHT}" rx="15" fill="{t["bg"]}"/>\n'
        f'  <text x="25" y="34" class="header">Most Used Languages</text>\n'
        f'  <defs>\n'
        f'    <clipPath id="lang-bar-clip">\n'
        f'      <rect x="{bar_x:g}" y="{bar_y:g}" width="{bar_w:g}" height="{bar_h:g}" rx="4"/>\n'
        f'    </clipPath>\n'
        f'  </defs>\n'
        f'  <g clip-path="url(#lang-bar-clip)">\n'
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


def update_extra_cards():
    """Fetch current stats/languages for today.USER_NAME and write all 4 extra SVGs."""
    stats = fetch_card_stats(today.USER_NAME)
    return write_cards(stats)
