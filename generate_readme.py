"""Run the profile README generator with GitHub Actions-safe statistics.

GitHub's built-in ``GITHUB_TOKEN`` is scoped to the current repository. Public
owner repository and star totals are therefore fetched through GitHub's public
REST endpoint, while the configured ``ACCESS_TOKEN`` is used for complete
contribution data.

Private commit and LOC statistics are aggregated in memory. Only public
repositories are written to the persistent repository cache, so private
repository names, hashes, commit counts, and per-repository LOC never enter the
public Git history.
"""

import argparse
import re
from urllib.parse import quote

import requests

import profile_cards
import today

PUBLIC_REPOSITORIES_URL = "https://api.github.com/users/{username}/repos"
PUBLIC_PAGE_SIZE = 100
GITHUB_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
LEGACY_PROFILE_BOT_NAME = "Vikbg/GitHub-Actions-Bot"
_PUBLIC_STATS_CACHE = None
_PRIVATE_COMMIT_COUNT = 0
_PRIVATE_CONTRIBUTED_REPO_COUNT = 0
_ORIGINAL_COMMIT_COUNTER = today.commit_counter


def _validate_github_username(username):
    """Validate and URL-encode a GitHub login before interpolating into REST URLs."""
    if not isinstance(username, str) or not GITHUB_USERNAME_RE.fullmatch(username):
        raise ValueError(f"Invalid GitHub username: {username!r}")
    return quote(username, safe="")


def _fetch_public_repositories_page(username, page, headers):
    """Fetch one page of public owner repositories, retrying transient errors."""
    safe_user = _validate_github_username(username)
    url = PUBLIC_REPOSITORIES_URL.format(username=safe_user)
    response = None
    for attempt in range(2):
        try:
            response = requests.get(
                url,
                params={
                    "type": "owner",
                    "sort": "full_name",
                    "direction": "asc",
                    "per_page": PUBLIC_PAGE_SIZE,
                    "page": page,
                },
                headers=headers,
                timeout=30,
            )
        except requests.RequestException as error:
            if attempt == 0:
                continue
            raise RuntimeError(f"public_repository_stats request failed: {error}") from error
        if response.status_code < 500 or attempt == 1:
            return response
    return response


def public_repository_stats(username):
    """Return public owner repository and star totals using the REST API."""
    global _PUBLIC_STATS_CACHE

    if _PUBLIC_STATS_CACHE is not None:
        return _PUBLIC_STATS_CACHE

    base_headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "diogoslsceno-profile-readme",
    }
    auth_headers = {**base_headers, **today.HEADERS} if today.HEADERS else base_headers

    repository_count = 0
    star_count = 0
    page = 1

    while True:
        response = _fetch_public_repositories_page(username, page, auth_headers)
        if response.status_code in (401, 403) and auth_headers is not base_headers:
            auth_headers = base_headers
            response = _fetch_public_repositories_page(username, page, base_headers)

        if response.status_code != 200:
            snippet = (response.text or "")[:300]
            raise RuntimeError(
                f"public_repository_stats failed with status {response.status_code}: {snippet}"
            )

        repositories = response.json()
        if not isinstance(repositories, list):
            raise RuntimeError(
                f"public_repository_stats returned an unexpected response: {repositories}"
            )

        repository_count += len(repositories)
        star_count += sum(
            int(repository.get("stargazers_count", 0))
            for repository in repositories
        )

        if len(repositories) < PUBLIC_PAGE_SIZE:
            break
        page += 1

    _PUBLIC_STATS_CACHE = {
        "repos": repository_count,
        "stars": star_count,
    }
    return _PUBLIC_STATS_CACHE


def public_contributed_repo_count(comment_size):
    """Count cached public repositories that contain at least one user commit."""
    try:
        lines = today.cache_file_path().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return 0

    contributed = 0
    for line in lines[comment_size:]:
        parts = line.split()
        if len(parts) >= 3 and parts[2].isdigit() and int(parts[2]) > 0:
            contributed += 1
    return contributed


def actions_safe_repo_stats(count_type, owner_affiliation):
    """Return public owner stats or true per-user contributed-repository totals."""
    today.query_count("graph_repos_stars")
    affiliations = list(owner_affiliation)

    if affiliations == ["OWNER"]:
        return public_repository_stats(today.USER_NAME).get(count_type, 0)
    if count_type == "repos":
        return (
            public_contributed_repo_count(today.COMMENT_BLOCK_SIZE)
            + _PRIVATE_CONTRIBUTED_REPO_COUNT
        )
    return 0


def is_legacy_profile_generator_commit(owner, repo_name, commit):
    """Identify old README-generator commits that were attributed to the user."""
    profile_repository = (
        owner.casefold() == today.USER_NAME.casefold()
        and repo_name.casefold() == today.USER_NAME.casefold()
    )
    author = commit.get("author") or {}
    return profile_repository and author.get("name") == LEGACY_PROFILE_BOT_NAME


def _accumulate_public_history_page(owner, repo_name, history, addition_total, deletion_total, my_commits):
    for edge in history["edges"]:
        commit = edge["node"]
        author = commit.get("author") or {}
        user = author.get("user") or {}
        if user.get("id") != today.OWNER_ID:
            continue
        if is_legacy_profile_generator_commit(owner, repo_name, commit):
            continue
        my_commits += 1
        addition_total += commit["additions"]
        deletion_total += commit["deletions"]
    return addition_total, deletion_total, my_commits


def actions_safe_public_loc_counter_one_repo(
    owner,
    repo_name,
    cache_rows,
    cache_header,
    history,
    addition_total,
    deletion_total,
    my_commits,
):
    """Count one pre-fetched public history page while excluding legacy generator commits."""
    addition_total, deletion_total, my_commits = _accumulate_public_history_page(
        owner, repo_name, history, addition_total, deletion_total, my_commits
    )
    if not history["pageInfo"]["hasNextPage"]:
        return addition_total, deletion_total, my_commits

    return actions_safe_public_recursive_loc(
        owner,
        repo_name,
        cache_rows,
        cache_header,
        addition_total,
        deletion_total,
        my_commits,
        history["pageInfo"]["endCursor"],
    )


def _iter_author_repo_loc(
    operation_name,
    owner,
    repo_name,
    cursor=None,
    addition_total=0,
    deletion_total=0,
    my_commits=0,
    exclude_legacy_bot=False,
    partial_cache=None,
):
    """Iteratively accumulate author-filtered additions/deletions/commits for one repo."""
    include_author_name = "name\n" if exclude_legacy_bot else ""
    query = f"""
    query ($repo_name: String!, $owner: String!, $cursor: String, $author_id: ID!) {{
        repository(name: $repo_name, owner: $owner) {{
            defaultBranchRef {{
                target {{
                    ... on Commit {{
                        history(first: 100, after: $cursor, author: {{id: $author_id}}) {{
                            edges {{
                                node {{
                                    ... on Commit {{
                                        author {{
                                            {include_author_name}user {{
                                                id
                                            }}
                                        }}
                                        deletions
                                        additions
                                    }}
                                }}
                            }}
                            pageInfo {{
                                endCursor
                                hasNextPage
                            }}
                        }}
                    }}
                }}
            }}
        }}
    }}"""

    current_cursor = cursor
    while True:
        today.query_count("recursive_loc")
        data = today.graphql_request(
            operation_name,
            query,
            {
                "repo_name": repo_name,
                "owner": owner,
                "cursor": current_cursor,
                "author_id": today.OWNER_ID,
            },
            partial_cache=partial_cache,
        )
        repository = data.get("repository")
        if repository is None:
            return addition_total, deletion_total, my_commits
        branch = repository.get("defaultBranchRef")
        if branch is None:
            return addition_total, deletion_total, my_commits

        history = branch["target"]["history"]
        addition_total, deletion_total, my_commits = _accumulate_public_history_page(
            owner,
            repo_name,
            history,
            addition_total,
            deletion_total,
            my_commits,
        ) if exclude_legacy_bot else today._accumulate_history_page(
            history,
            addition_total,
            deletion_total,
            my_commits,
        )

        if not history["pageInfo"]["hasNextPage"]:
            return addition_total, deletion_total, my_commits
        current_cursor = history["pageInfo"]["endCursor"]


def actions_safe_public_recursive_loc(
    owner,
    repo_name,
    cache_rows,
    cache_header,
    addition_total=0,
    deletion_total=0,
    my_commits=0,
    cursor=None,
):
    """Scan only the profile user's commits for one public repository (iterative)."""
    return _iter_author_repo_loc(
        "actions_safe_public_recursive_loc",
        owner,
        repo_name,
        cursor=cursor,
        addition_total=addition_total,
        deletion_total=deletion_total,
        my_commits=my_commits,
        exclude_legacy_bot=True,
        partial_cache=(cache_rows, cache_header),
    )


def uncached_private_repo_loc(
    owner,
    repo_name,
    cursor=None,
    addition_total=0,
    deletion_total=0,
    my_commits=0,
):
    """Count one private repository in memory without persisting repository metadata."""
    return _iter_author_repo_loc(
        "uncached_private_repo_loc",
        owner,
        repo_name,
        cursor=cursor,
        addition_total=addition_total,
        deletion_total=deletion_total,
        my_commits=my_commits,
        exclude_legacy_bot=False,
        partial_cache=None,
    )


def private_safe_loc_query(owner_affiliation, comment_size=0, force_cache=False):
    """Aggregate public cached stats plus private in-memory stats."""
    global _PRIVATE_COMMIT_COUNT, _PRIVATE_CONTRIBUTED_REPO_COUNT
    _PRIVATE_COMMIT_COUNT = 0
    _PRIVATE_CONTRIBUTED_REPO_COUNT = 0

    query = """
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String, $author_id: ID!) {
        user(login: $login) {
            repositories(first: 60, after: $cursor, ownerAffiliations: $owner_affiliation) {
                edges {
                    node {
                        ... on Repository {
                            nameWithOwner
                            isPrivate
                            defaultBranchRef {
                                target {
                                    ... on Commit {
                                        history(author: {id: $author_id}) {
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
        today.query_count("loc_query")
        data = today.graphql_request(
            "private_safe_loc_query",
            query,
            {
                "owner_affiliation": owner_affiliation,
                "login": today.USER_NAME,
                "cursor": cursor,
                "author_id": today.OWNER_ID,
            },
        )
        user = data.get("user") if isinstance(data, dict) else None
        if user is None:
            raise RuntimeError(f"private_safe_loc_query: GitHub user '{today.USER_NAME}' inaccessible.")
        repositories = user["repositories"]
        edges.extend(repositories["edges"])
        if not repositories["pageInfo"]["hasNextPage"]:
            break
        cursor = repositories["pageInfo"]["endCursor"]

    public_edges = [edge for edge in edges if not edge["node"].get("isPrivate", False)]
    private_edges = [edge for edge in edges if edge["node"].get("isPrivate", False)]

    public_loc = today.cache_builder(
        public_edges,
        comment_size,
        force_cache,
        repo_loc_fn=actions_safe_public_recursive_loc,
    )
    private_additions = 0
    private_deletions = 0

    for edge in private_edges:
        node = edge["node"]
        branch = node.get("defaultBranchRef")
        history = None if branch is None else branch["target"]["history"]
        if history is None or int(history["totalCount"]) == 0:
            continue

        owner, repo_name = node["nameWithOwner"].split("/", 1)
        additions, deletions, commits = uncached_private_repo_loc(owner, repo_name)
        private_additions += additions
        private_deletions += deletions
        _PRIVATE_COMMIT_COUNT += commits
        if commits > 0:
            _PRIVATE_CONTRIBUTED_REPO_COUNT += 1

    return [
        public_loc[0] + private_additions,
        public_loc[1] + private_deletions,
        public_loc[2] + private_additions - private_deletions,
        public_loc[3],
    ]


def actions_safe_commit_counter(comment_size):
    """Add in-memory private commits to the public cached commit total."""
    return _ORIGINAL_COMMIT_COUNTER(comment_size) + _PRIVATE_COMMIT_COUNT


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate GitHub profile SVG stats and cards.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute stats without modifying SVG files on disk.",
    )
    args = parser.parse_args(argv)

    summary = today.run_profile_update(
        repo_stats_fn=actions_safe_repo_stats,
        loc_query_fn=private_safe_loc_query,
        commit_counter_fn=actions_safe_commit_counter,
        dry_run=args.dry_run,
    )
    if not args.dry_run:
        profile_cards.update_extra_cards(followers_total=summary["followers"])


if __name__ == "__main__":
    main()
