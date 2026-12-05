"""Copyright 2026 Vikbg.

SPDX-License-Identifier: Apache-2.0
Keep the attribution notice from the repository docs/NOTICE file when redistributing.
"""

import datetime
import hashlib
import os
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dateutil import relativedelta
from dotenv import load_dotenv
from lxml import etree

# GitHub API and local file layout used by the script.
GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
CACHE_DIR = Path("cache")
SVG_FILES = ("dark_mode.svg", "light_mode.svg")
SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")

# Fixed values that shape the generated README content.
COMMENT_BLOCK_SIZE = 7
BIRTHDAY = datetime.datetime(2004, 11, 6)
CACHE_COMMENT_LINE = "This line is a comment block. Write whatever you want here.\n"
TRANSIENT_HTTP_STATUSES = frozenset({429, 502, 503, 504})

# Hardened XML parser to prevent XXE, DTD loading, and network access.
_SAFE_XML_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    dtd_validation=False,
    huge_tree=False,
)

HTTP_SESSION = requests.Session()

# Shared visible widths used by the profile card alignment engine.
PROFILE_ROW_WIDTH = 60
STATS_LEFT_COLUMN_WIDTH = 34
STATS_SEPARATOR = " |  "

# Simple rows share one renderer so changing a value never requires recounting dots manually.
SIMPLE_ROW_SPECS = (
    ("os_dots", "os_value", ". OS:"),
    ("age_data_dots", "age_data", ". Uptime:"),
    ("host_dots", "host_value", ". Host:"),
    ("kernel_dots", "kernel_value", ". Kernel:"),
    ("ide_dots", "ide_value", ". IDE:"),
    (
        "languages_programming_dots",
        "languages_programming_value",
        ". Languages.Programming:",
    ),
    ("languages_computer_dots", "languages_computer_value", ". Languages.Computer:"),
    ("languages_real_dots", "languages_real_value", ". Languages.Real:"),
    ("hobbies_software_dots", "hobbies_software_value", ". Hobbies.Software:"),
    ("hobbies_systems_dots", "hobbies_systems_value", ". Hobbies.Systems:"),
    ("hobbies_others_dots", "hobbies_others_value", ". Hobbies.Others:"),
    ("email_dots", "email_value", ". Email.Work:"),
)

# Simple runtime counters so the script can report how many GraphQL calls each path used.
QUERY_COUNT = {
    "user_getter": 0,
    "follower_getter": 0,
    "graph_repos_stars": 0,
    "recursive_loc": 0,
    "loc_query": 0,
}

# Runtime state is populated after environment configuration and user lookup.
HEADERS = {}
USER_NAME = ""
OWNER_ID = None


def parse(filename):
    """Parse one local XML/SVG file safely with external entities and network disabled."""
    return etree.parse(os.fspath(filename), _SAFE_XML_PARSER)


def require_env(name):
    """Read one required environment variable and fail early if missing."""
    value = os.getenv(name)
    if value:
        return value
    raise RuntimeError(f"Missing required environment variable: {name}")


def configure_environment():
    """Load optional .env and configure authorization headers + username."""
    global HEADERS, USER_NAME
    load_dotenv()
    access_token = require_env("ACCESS_TOKEN")
    USER_NAME = require_env("USER_NAME")
    HEADERS = {"authorization": f"token {access_token}"}


def cache_file_path():
    """Derive the per-user cache filename from the GitHub login."""
    hashed_user = hashlib.sha256(USER_NAME.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{hashed_user}.txt"


def format_plural(value):
    """Return the plural suffix used by the age formatter."""
    return "s" if value != 1 else ""


def format_age(birthday, reference_date=None):
    """Convert birthday into an uptime string anchored to America/Sao_Paulo calendar dates."""
    if reference_date is None:
        today_date = datetime.datetime.now(SAO_PAULO_TZ).date()
    elif isinstance(reference_date, datetime.datetime):
        today_date = reference_date.date()
    else:
        today_date = reference_date

    birth_date = birthday.date() if isinstance(birthday, datetime.datetime) else birthday
    diff = relativedelta.relativedelta(today_date, birth_date)
    parts = [
        f"{diff.years} year{format_plural(diff.years)}",
        f"{diff.months} month{format_plural(diff.months)}",
        f"{diff.days} day{format_plural(diff.days)}",
    ]
    suffix = " \U0001f382" if diff.months == 0 and diff.days == 0 else ""
    return ", ".join(parts) + suffix


def raise_request_error(operation_name, response):
    """Turn an HTTP error into a concise exception with bounded response output."""
    if response.status_code == 403:
        raise RuntimeError(
            "Too many requests in a short amount of time. GitHub returned 403."
        )
    snippet = (response.text or "")[:300]
    raise RuntimeError(
        f"{operation_name} failed with status {response.status_code}: "
        f"{snippet}. Query counts: {QUERY_COUNT}"
    )


def graphql_request(operation_name, query, variables, partial_cache=None):
    """Send one GraphQL request with single transient retry and normalized errors."""
    response = None
    for attempt in range(2):
        try:
            response = HTTP_SESSION.post(
                GITHUB_GRAPHQL_URL,
                json={"query": query, "variables": variables},
                headers=HEADERS,
                timeout=30,
            )
        except requests.RequestException as error:
            if attempt == 0:
                time.sleep(1.0)
                continue
            if partial_cache is not None:
                force_close_file(*partial_cache)
            raise RuntimeError(f"{operation_name} request failed: {error}") from error

        if response.status_code in TRANSIENT_HTTP_STATUSES and attempt == 0:
            time.sleep(1.0)
            continue
        break

    assert response is not None
    if response.status_code != 200:
        if partial_cache is not None:
            force_close_file(*partial_cache)
        raise_request_error(operation_name, response)

    try:
        payload = response.json()
    except ValueError as error:
        if partial_cache is not None:
            force_close_file(*partial_cache)
        snippet = (response.text or "")[:300]
        raise RuntimeError(
            f"{operation_name} returned invalid JSON: {snippet}"
        ) from error

    if payload.get("errors"):
        if partial_cache is not None:
            force_close_file(*partial_cache)
        raise RuntimeError(
            f"{operation_name} returned GraphQL errors: {payload['errors']}"
        )

    data = payload.get("data")
    if data is None:
        if partial_cache is not None:
            force_close_file(*partial_cache)
        raise RuntimeError(f"{operation_name} returned null GraphQL data.")
    return data


def _require_user_node(data, operation_name):
    user = data.get("user") if isinstance(data, dict) else None
    if user is None:
        raise RuntimeError(f"{operation_name}: GitHub user '{USER_NAME}' not found or inaccessible.")
    return user


def graph_repos_stars(count_type, owner_affiliation):
    """Count either repositories or stars across all pages of a repository connection."""
    total_repositories = 0
    total_stars = 0
    cursor = None

    query = """
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 100, after: $cursor, ownerAffiliations: $owner_affiliation) {
                totalCount
                edges {
                    node {
                        ... on Repository {
                            stargazers {
                                totalCount
                            }
                        }
                    }
                }
                pageInfo {
                    endCursor
                    hasNextPage
                }
            }
        }
    }"""

    while True:
        query_count("graph_repos_stars")
        variables = {
            "owner_affiliation": owner_affiliation,
            "login": USER_NAME,
            "cursor": cursor,
        }
        data = graphql_request("graph_repos_stars", query, variables)
        repositories = _require_user_node(data, "graph_repos_stars")["repositories"]

        total_repositories = repositories["totalCount"]
        total_stars += stars_counter(repositories["edges"])

        if not repositories["pageInfo"]["hasNextPage"]:
            break
        cursor = repositories["pageInfo"]["endCursor"]

    if count_type == "repos":
        return total_repositories
    if count_type == "stars":
        return total_stars
    return 0


def _accumulate_history_page(history, addition_total, deletion_total, my_commits):
    """Accumulate additions/deletions/commits from one GraphQL history page."""
    for edge in history["edges"]:
        author = edge["node"].get("author") or {}
        user = author.get("user") or {}
        if user.get("id") == OWNER_ID:
            my_commits += 1
            addition_total += edge["node"]["additions"]
            deletion_total += edge["node"]["deletions"]
    return addition_total, deletion_total, my_commits


def recursive_loc(
    owner,
    repo_name,
    cache_rows,
    cache_header,
    addition_total=0,
    deletion_total=0,
    my_commits=0,
    cursor=None,
):
    """Traverse commit history iteratively for one repository (100 commits per page)."""
    query = """
    query ($repo_name: String!, $owner: String!, $cursor: String) {
        repository(name: $repo_name, owner: $owner) {
            defaultBranchRef {
                target {
                    ... on Commit {
                        history(first: 100, after: $cursor) {
                            edges {
                                node {
                                    ... on Commit {
                                        author {
                                            user {
                                                id
                                            }
                                        }
                                        deletions
                                        additions
                                    }
                                }
                            }
                            pageInfo {
                                endCursor
                                hasNextPage
                            }
                        }
                    }
                }
            }
        }
    }"""

    current_cursor = cursor
    while True:
        query_count("recursive_loc")
        variables = {"repo_name": repo_name, "owner": owner, "cursor": current_cursor}
        data = graphql_request(
            "recursive_loc",
            query,
            variables,
            partial_cache=(cache_rows, cache_header),
        )
        repository = data.get("repository")
        if repository is None:
            return addition_total, deletion_total, my_commits
        branch = repository.get("defaultBranchRef")
        if branch is None:
            return 0, 0, 0

        history = branch["target"]["history"]
        addition_total, deletion_total, my_commits = _accumulate_history_page(
            history, addition_total, deletion_total, my_commits
        )
        if not history["pageInfo"]["hasNextPage"]:
            return addition_total, deletion_total, my_commits
        current_cursor = history["pageInfo"]["endCursor"]


def loc_counter_one_repo(
    owner,
    repo_name,
    cache_rows,
    cache_header,
    history,
    addition_total,
    deletion_total,
    my_commits,
):
    """Consume one pre-fetched history page and paginate iteratively if more pages exist."""
    addition_total, deletion_total, my_commits = _accumulate_history_page(
        history, addition_total, deletion_total, my_commits
    )
    if not history["pageInfo"]["hasNextPage"]:
        return addition_total, deletion_total, my_commits

    return recursive_loc(
        owner,
        repo_name,
        cache_rows,
        cache_header,
        addition_total,
        deletion_total,
        my_commits,
        history["pageInfo"]["endCursor"],
    )


def loc_query(owner_affiliation, comment_size=0, force_cache=False):
    """Fetch every repository that should contribute to LOC stats, then hand to cache layer."""
    query = """
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 60, after: $cursor, ownerAffiliations: $owner_affiliation) {
                edges {
                    node {
                        ... on Repository {
                            nameWithOwner
                            defaultBranchRef {
                                target {
                                    ... on Commit {
                                        history {
                                            totalCount
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                pageInfo {
                    endCursor
                    hasNextPage
                }
            }
        }
    }"""

    cursor = None
    edges = []
    while True:
        query_count("loc_query")
        variables = {
            "owner_affiliation": owner_affiliation,
            "login": USER_NAME,
            "cursor": cursor,
        }
        data = graphql_request("loc_query", query, variables)
        repositories = _require_user_node(data, "loc_query")["repositories"]
        edges.extend(repositories["edges"])
        if not repositories["pageInfo"]["hasNextPage"]:
            break
        cursor = repositories["pageInfo"]["endCursor"]

    return cache_builder(edges, comment_size, force_cache)


def comment_block_lines(comment_size):
    """Build the placeholder comment block stored at the top of each cache file."""
    return [CACHE_COMMENT_LINE for _ in range(comment_size)]


def _parse_existing_cache_rows(lines, comment_size):
    """Index valid existing cache rows by 64-hex repo hash without losing data on resize."""
    rows_by_hash = {}
    for raw_line in lines[comment_size:]:
        parts = raw_line.split()
        if (
            len(parts) == 5
            and len(parts[0]) == 64
            and all(part.isdigit() for part in parts[1:])
        ):
            rows_by_hash[parts[0]] = raw_line if raw_line.endswith("\n") else f"{raw_line}\n"
    return rows_by_hash


def cache_builder(
    edges,
    comment_size,
    force_cache,
    loc_add=0,
    loc_del=0,
    repo_loc_fn=None,
):
    """Maintain per-repo LOC cache indexed by hash so repo additions/removals never wipe cache."""
    cached = True
    filename = cache_file_path()
    filename.parent.mkdir(parents=True, exist_ok=True)
    fetch_repo_loc = recursive_loc if repo_loc_fn is None else repo_loc_fn

    if filename.exists():
        data = filename.read_text(encoding="utf-8").splitlines(keepends=True)
    else:
        cached = False
        data = comment_block_lines(comment_size)

    cache_header = list(data[:comment_size])
    if len(cache_header) < comment_size:
        cache_header.extend(comment_block_lines(comment_size - len(cache_header)))

    existing_by_hash = {} if force_cache else _parse_existing_cache_rows(data, comment_size)
    if force_cache or len(data) - comment_size != len(edges):
        cached = False

    cache_rows = []
    for edge in edges:
        repository_name = edge["node"]["nameWithOwner"]
        expected_hash = hashlib.sha256(repository_name.encode("utf-8")).hexdigest()
        existing_row = existing_by_hash.get(expected_hash)
        cache_rows.append(existing_row or f"{expected_hash} 0 0 0 0\n")

    for index, edge in enumerate(edges):
        repository_name = edge["node"]["nameWithOwner"]
        expected_hash = hashlib.sha256(repository_name.encode("utf-8")).hexdigest()
        _, stored_commit_count, *_ = cache_rows[index].split()

        branch = edge["node"].get("defaultBranchRef")
        history = None if branch is None else branch["target"]["history"]
        current_commit_count = 0 if history is None else history["totalCount"]

        if force_cache or int(stored_commit_count) != current_commit_count:
            cached = False
            if current_commit_count == 0:
                cache_rows[index] = f"{expected_hash} 0 0 0 0\n"
                continue

            owner, repo_name = repository_name.split("/", 1)
            additions, deletions, my_commits = fetch_repo_loc(
                owner,
                repo_name,
                cache_rows,
                cache_header,
            )
            cache_rows[index] = (
                f"{expected_hash} {current_commit_count} {my_commits} "
                f"{additions} {deletions}\n"
            )

    with filename.open("w", encoding="utf-8") as handle:
        handle.writelines(cache_header)
        handle.writelines(cache_rows)

    for line in cache_rows:
        _, _, _, added_lines, deleted_lines = line.split()
        loc_add += int(added_lines)
        loc_del += int(deleted_lines)

    return [loc_add, loc_del, loc_add - loc_del, cached]


def flush_cache(edges, filename, comment_size):
    """Rewrite the cache file with zeroed rows for every edge while keeping the header."""
    filename = Path(filename)
    filename.parent.mkdir(parents=True, exist_ok=True)
    try:
        cache_header = filename.read_text(encoding="utf-8").splitlines(keepends=True)[:comment_size]
    except FileNotFoundError:
        cache_header = []

    if len(cache_header) < comment_size:
        cache_header.extend(comment_block_lines(comment_size - len(cache_header)))

    with filename.open("w", encoding="utf-8") as handle:
        handle.writelines(cache_header[:comment_size])
        for edge in edges:
            repository_name = edge["node"]["nameWithOwner"]
            repository_hash = hashlib.sha256(repository_name.encode("utf-8")).hexdigest()
            handle.write(f"{repository_hash} 0 0 0 0\n")


def force_close_file(cache_rows, cache_header):
    """Persist partially updated cache rows before raising from an interrupted run."""
    filename = cache_file_path()
    filename.parent.mkdir(parents=True, exist_ok=True)
    with filename.open("w", encoding="utf-8") as handle:
        handle.writelines(cache_header)
        handle.writelines(cache_rows)
    print(f"Saved partial cache data to {filename}.")


def stars_counter(edges):
    """Sum stargazer counts for the repositories on one GraphQL page."""
    return sum(edge["node"]["stargazers"]["totalCount"] for edge in edges)


def svg_overwrite(
    filename,
    age_data,
    commit_data,
    star_data,
    repo_data,
    contrib_data,
    follower_data,
    loc_data,
):
    """Open one SVG template, replace dynamic values, and align every rendered row."""
    tree = parse(filename)
    root = tree.getroot()

    replace_display_value(root, "age_data", age_data)
    replace_display_value(root, "commit_data", commit_data)
    replace_display_value(root, "star_data", star_data)
    replace_display_value(root, "repo_data", repo_data)
    replace_display_value(root, "contrib_data", contrib_data)
    replace_display_value(root, "follower_data", follower_data)
    replace_display_value(root, "loc_data", loc_data[2])
    replace_display_value(root, "loc_add", format_compact_number(loc_data[0]))
    replace_display_value(root, "loc_del", format_compact_number(loc_data[1]))

    align_simple_rows(root)
    align_stats_rows(root)
    align_loc_row(root)
    tree.write(os.fspath(filename), encoding="utf-8", xml_declaration=True)


def format_display_text(value):
    """Normalize values to the exact text form shown inside the SVG card."""
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def replace_display_value(root, element_id, value):
    """Replace one required SVG value node and return the final visible text."""
    text = format_display_text(value)
    require_svg_element(root, element_id).text = text
    return text


def require_svg_element(root, element_id):
    """Return one required SVG node safely without interpolating into XPath selectors."""
    for element in root.iter():
        if element.get("id") == element_id:
            return element
    raise ValueError(f"missing required SVG element: {element_id}")


def svg_visible_text(element):
    """Read the visible text of an SVG node, including text nested inside links."""
    return "".join(element.itertext())


def build_dot_leader(width):
    """Build a dot leader with an exact visible width."""
    if width <= 0:
        return ""
    if width == 1:
        return " "
    if width == 2:
        return ". "
    return " " + ("." * (width - 2)) + " "


def set_aligned_dots(
    root,
    dots_id,
    prefix_text,
    value_text,
    suffix_text="",
    target_width=PROFILE_ROW_WIDTH,
):
    """Align one value row to target_width while keeping one separator space on overflow."""
    requested_width = target_width - len(prefix_text) - len(value_text) - len(suffix_text)
    padding_width = max(1, requested_width)
    dots = build_dot_leader(padding_width)
    require_svg_element(root, dots_id).text = dots
    return len(prefix_text) + len(dots) + len(value_text) + len(suffix_text)


def align_simple_rows(root):
    """Recompute every simple profile row from its current value in the SVG template."""
    for dots_id, value_id, prefix_text in SIMPLE_ROW_SPECS:
        value_text = svg_visible_text(require_svg_element(root, value_id))
        set_aligned_dots(root, dots_id, prefix_text, value_text)


def stats_separator(current_width):
    """Keep the second GitHub Stats column aligned when width permits."""
    return (" " * max(0, STATS_LEFT_COLUMN_WIDTH - current_width)) + STATS_SEPARATOR


def align_stats_rows(root):
    """Align both two-column GitHub Stats rows from the final displayed values."""
    repo_text = svg_visible_text(require_svg_element(root, "repo_data"))
    contrib_text = svg_visible_text(require_svg_element(root, "contrib_data"))
    star_text = svg_visible_text(require_svg_element(root, "star_data"))
    commit_text = svg_visible_text(require_svg_element(root, "commit_data"))
    follower_text = svg_visible_text(require_svg_element(root, "follower_data"))

    repo_suffix = f" {{Contributed: {contrib_text}}}"
    repo_left_width = set_aligned_dots(
        root,
        "repo_data_dots",
        ". Repos:",
        repo_text,
        suffix_text=repo_suffix,
        target_width=STATS_LEFT_COLUMN_WIDTH,
    )
    repo_gap = stats_separator(repo_left_width)
    require_svg_element(root, "repo_stats_gap").text = repo_gap
    repo_dots = require_svg_element(root, "repo_data_dots").text or ""
    set_aligned_dots(
        root,
        "star_data_dots",
        f". Repos:{repo_dots}{repo_text}{repo_suffix}{repo_gap}Stars:",
        star_text,
        target_width=PROFILE_ROW_WIDTH,
    )

    commit_left_width = set_aligned_dots(
        root,
        "commit_data_dots",
        ". Commits:",
        commit_text,
        target_width=STATS_LEFT_COLUMN_WIDTH,
    )
    commit_gap = stats_separator(commit_left_width)
    require_svg_element(root, "commit_stats_gap").text = commit_gap
    commit_dots = require_svg_element(root, "commit_data_dots").text or ""
    set_aligned_dots(
        root,
        "follower_data_dots",
        f". Commits:{commit_dots}{commit_text}{commit_gap}Followers:",
        follower_text,
        target_width=PROFILE_ROW_WIDTH,
    )


def align_loc_row(root):
    """Align the complete LOC row while keeping the deletion fragment free of dot padding."""
    net_text = svg_visible_text(require_svg_element(root, "loc_data"))
    added_text = svg_visible_text(require_svg_element(root, "loc_add"))
    deleted_text = svg_visible_text(require_svg_element(root, "loc_del"))
    suffix = f" ( +{added_text}, -{deleted_text} )"
    set_aligned_dots(
        root,
        "loc_data_dots",
        ". GitHub LOC:",
        net_text,
        suffix_text=suffix,
        target_width=PROFILE_ROW_WIDTH,
    )
    require_svg_element(root, "loc_del_dots").text = ""


def format_compact_number(value, suffix_k="K", million_decimals=2, k_decimals=1):
    """Shorten integers into compact K/M strings while avoiding 1000K rounding artifacts."""
    if isinstance(value, str):
        normalized = value.replace(",", "").strip().upper()
        if normalized.endswith(("M", "K")):
            return value
        value = int(normalized)

    absolute_value = abs(value)
    if absolute_value >= 1_000_000:
        formatted = f"{value / 1_000_000:.{million_decimals}f}".rstrip("0").rstrip(".")
        return f"{formatted}M"
    if absolute_value >= 1_000:
        rounded_k = round(absolute_value / 1_000, k_decimals)
        if rounded_k >= 1_000:
            formatted = f"{value / 1_000_000:.{million_decimals}f}".rstrip("0").rstrip(".")
            return f"{formatted}M"
        formatted = f"{value / 1_000:.{k_decimals}f}".rstrip("0").rstrip(".")
        return f"{formatted}{suffix_k}"
    return str(value)


def commit_counter(comment_size):
    """Read the cache file and sum only the validated 'my commits' column."""
    filename = cache_file_path()
    try:
        data = filename.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return 0

    total_commits = 0
    for line in data[comment_size:]:
        parts = line.split()
        if len(parts) >= 3 and parts[2].isdigit():
            total_commits += int(parts[2])
    return total_commits


def user_getter(username):
    """Fetch the GitHub node id used to identify commits authored by the profile user."""
    query_count("user_getter")
    query = """
    query($login: String!){
        user(login: $login) {
            id
        }
    }"""
    data = graphql_request("user_getter", query, {"login": username})
    return _require_user_node(data, "user_getter")["id"]


def follower_getter(username):
    """Fetch the follower count shown on the SVG card."""
    query_count("follower_getter")
    query = """
    query($login: String!){
        user(login: $login) {
            followers {
                totalCount
            }
        }
    }"""
    data = graphql_request("follower_getter", query, {"login": username})
    return int(_require_user_node(data, "follower_getter")["followers"]["totalCount"])


def query_count(function_name):
    """Increment the per-function GraphQL counter reported at the end of execution."""
    QUERY_COUNT[function_name] += 1


def perf_counter(function, *args):
    """Run one function and return both its result and elapsed wall-clock seconds."""
    start = time.perf_counter()
    result = function(*args)
    return result, time.perf_counter() - start


def print_duration(label, duration):
    """Print one timing line in a compact human-readable format."""
    metric = f"{duration:.4f} s" if duration > 1 else f"{duration * 1000:.4f} ms"
    print(f"   {label + ':':<20}{metric:>12}")


def update_svg_files(
    age_data,
    commit_data,
    star_data,
    repo_data,
    contrib_data,
    follower_data,
    loc_data,
):
    """Apply the same computed values to both neofetch SVG variants."""
    for svg_file in SVG_FILES:
        svg_overwrite(
            svg_file,
            age_data,
            commit_data,
            star_data,
            repo_data,
            contrib_data,
            follower_data,
            loc_data,
        )


def run_profile_update(
    repo_stats_fn=None,
    loc_query_fn=None,
    commit_counter_fn=None,
    dry_run=False,
):
    """Run the profile update pipeline with optional dependency injection (no monkey-patching)."""
    global OWNER_ID

    configure_environment()
    stats_fn = graph_repos_stars if repo_stats_fn is None else repo_stats_fn
    loc_fn = loc_query if loc_query_fn is None else loc_query_fn
    commits_fn = commit_counter if commit_counter_fn is None else commit_counter_fn

    print("Calculation times:")

    OWNER_ID, user_time = perf_counter(user_getter, USER_NAME)
    print(OWNER_ID)
    print_duration("account data", user_time)

    age_data, age_time = perf_counter(format_age, BIRTHDAY)
    print_duration("age calculation", age_time)

    total_loc, loc_time = perf_counter(
        loc_fn,
        ["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"],
        COMMENT_BLOCK_SIZE,
    )
    print_duration("LOC (cached)" if total_loc[-1] else "LOC (no cache)", loc_time)

    commit_data, commit_time = perf_counter(commits_fn, COMMENT_BLOCK_SIZE)
    print_duration("commit count", commit_time)

    star_data, star_time = perf_counter(stats_fn, "stars", ["OWNER"])
    print_duration("stars", star_time)

    repo_data, repo_time = perf_counter(stats_fn, "repos", ["OWNER"])
    print_duration("repos", repo_time)

    contrib_data, contrib_time = perf_counter(
        stats_fn,
        "repos",
        ["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"],
    )
    print_duration("contributed repos", contrib_time)

    follower_data, follower_time = perf_counter(follower_getter, USER_NAME)
    print_duration("followers", follower_time)

    formatted_loc = [f"{value:,}" for value in total_loc[:-1]]

    if not dry_run:
        update_svg_files(
            age_data,
            commit_data,
            star_data,
            repo_data,
            contrib_data,
            follower_data,
            formatted_loc,
        )

    total_runtime = (
        user_time
        + age_time
        + loc_time
        + commit_time
        + star_time
        + repo_time
        + contrib_time
        + follower_time
    )
    print(f"{'Total function time:':<21} {total_runtime:>11.4f} s")
    print(f"Total GitHub GraphQL API calls: {sum(QUERY_COUNT.values()):>3}")
    for function_name, count in QUERY_COUNT.items():
        print(f"   {function_name + ':':<25} {count:>6}")

    return {
        "owner_id": OWNER_ID,
        "age": age_data,
        "commits": commit_data,
        "stars": star_data,
        "repos": repo_data,
        "contributed": contrib_data,
        "followers": follower_data,
        "loc": formatted_loc,
    }


def main():
    """Standalone entrypoint using today.py's default GraphQL providers."""
    return run_profile_update()


if __name__ == "__main__":
    main()
