"""Regression tests for AppSec, workflow pinning, WCAG contrast, cache, and reliability."""

import datetime
import hashlib
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests
from lxml import etree

import generate_readme
import profile_cards
import profile_theme
import today

SHA_USE_RE = re.compile(r"uses:\s*([^\s@#]+)@([0-9a-f]{40})\b")


class WorkflowSecurityTests(unittest.TestCase):
    def _assert_all_actions_sha_pinned(self, workflow_path):
        text = Path(workflow_path).read_text(encoding="utf-8")
        uses_lines = [line.strip() for line in text.splitlines() if "uses:" in line]
        self.assertGreater(len(uses_lines), 0)
        for line in uses_lines:
            self.assertRegex(line, SHA_USE_RE, f"Action must be commit-SHA pinned: {line}")
        return text

    def test_build_workflow_uses_pinned_shas_and_timeout(self):
        text = self._assert_all_actions_sha_pinned(".github/workflows/build.yaml")
        self.assertIn("timeout-minutes:", text)
        self.assertIn("python scripts/build_svgs.py --check", text)

    def test_pacman_workflow_uses_pinned_shas_and_never_exposes_access_token(self):
        text = self._assert_all_actions_sha_pinned(".github/workflows/pacman.yaml")
        self.assertNotIn("secrets.ACCESS_TOKEN", text)
        self.assertIn("github.token", text)


class AppSecTests(unittest.TestCase):
    def test_parse_blocks_external_xml_entities(self):
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "xxe.svg"
            secret = Path(tmp) / "secret.txt"
            secret.write_text("TOP_SECRET", encoding="utf-8")
            svg_path.write_text(
                f'<?xml version="1.0"?>'
                f'<!DOCTYPE svg [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]>'
                f'<svg xmlns="http://www.w3.org/2000/svg"><text id="v">&xxe;</text></svg>',
                encoding="utf-8",
            )
            root = today.parse(svg_path).getroot()
            self.assertNotIn("TOP_SECRET", "".join(root.itertext()))

    def test_username_validation_rejects_path_traversal(self):
        self.assertEqual(generate_readme._validate_github_username("diogoslsceno"), "diogoslsceno")
        for bad in ("../other", "owner/repo", "user?x=1", "", "bad user"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                generate_readme._validate_github_username(bad)

    def test_hex_color_sanitizer_rejects_attribute_injection(self):
        self.assertEqual(profile_theme.sanitize_hex_color("#3572A5"), "#3572A5")
        self.assertEqual(
            profile_theme.sanitize_hex_color('#fff" onclick="alert(1)', fallback="#858585"),
            "#858585",
        )


class AccessibilityAndThemeTests(unittest.TestCase):
    def test_all_theme_text_tokens_meet_wcag_aa(self):
        for theme_name, tokens in profile_theme.THEMES.items():
            bg = tokens["bg"]
            for key in ("text", "key", "title", "value", "icon", "ring", "add", "del", "cc"):
                with self.subTest(theme=theme_name, token=key):
                    ratio = profile_theme.contrast_ratio(tokens[key], bg)
                    self.assertGreaterEqual(ratio, 4.5)

    def test_language_cards_have_accessible_swatches_and_sum_to_100(self):
        sample = {
            "commits": 179,
            "prs": 2,
            "issues": 0,
            "contributed_to": 16,
            "reviews": 0,
            "stars": 1,
            "followers": 3,
            "languages": [
                {"name": "Python", "size": 5393, "pct": 53.92, "color": "#3572A5"},
                {"name": "C", "size": 1360, "pct": 13.60, "color": "#555555"},
                {"name": "JavaScript", "size": 713, "pct": 7.13, "color": "#f1e05a"},
            ],
        }
        pcts = profile_cards._allocate_percentages(
            [(item["name"], item["size"]) for item in sample["languages"]]
        )
        self.assertAlmostEqual(sum(pcts), 100.0, places=2)

        for theme_name, tokens in profile_theme.THEMES.items():
            for item in sample["languages"]:
                adjusted = profile_theme.accessible_swatch_color(item["color"], tokens["bg"])
                self.assertGreaterEqual(
                    profile_theme.contrast_ratio(adjusted, tokens["bg"]),
                    3.0,
                )

    def test_neofetch_svgs_include_viewbox_and_aria_attributes(self):
        for name in ("dark_mode.svg", "light_mode.svg"):
            root = today.parse(name).getroot()
            self.assertEqual(root.get("role"), "img")
            self.assertTrue(root.get("viewBox"))
            self.assertTrue(root.get("aria-label"))
            ascii_nodes = [el for el in root.iter() if el.get("class") == "ascii"]
            self.assertEqual(len(ascii_nodes), 1)
            self.assertEqual(ascii_nodes[0].get("aria-hidden"), "true")

    def test_write_cards_handles_empty_languages(self):
        empty_stats = {
            "commits": 0,
            "prs": 0,
            "issues": 0,
            "contributed_to": 0,
            "reviews": 0,
            "stars": 0,
            "followers": 0,
            "languages": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            written = profile_cards.write_cards(empty_stats, base_dir=tmp)
            self.assertEqual(len(written), 4)
            for path in written:
                etree.fromstring(path.read_bytes())


class CacheAndReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.orig_cache_dir = today.CACHE_DIR
        self.orig_user = today.USER_NAME
        self.orig_owner_id = today.OWNER_ID
        today.CACHE_DIR = Path(self.temp_dir.name) / "nested-cache"
        today.USER_NAME = "diogoslsceno"
        today.OWNER_ID = "owner-id"
        self.addCleanup(setattr, today, "CACHE_DIR", self.orig_cache_dir)
        self.addCleanup(setattr, today, "USER_NAME", self.orig_user)
        self.addCleanup(setattr, today, "OWNER_ID", self.orig_owner_id)

    def test_cache_builder_preserves_existing_repos_when_repo_added(self):
        repo_a = "diogoslsceno/repo-a"
        repo_b = "diogoslsceno/repo-b"
        hash_a = hashlib.sha256(repo_a.encode("utf-8")).hexdigest()
        cache_path = today.cache_file_path()
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            "".join(today.comment_block_lines(2)) + f"{hash_a} 5 4 120 20\n",
            encoding="utf-8",
        )

        edges = [
            {"node": {"nameWithOwner": repo_b, "defaultBranchRef": {"target": {"history": {"totalCount": 2}}}}},
            {"node": {"nameWithOwner": repo_a, "defaultBranchRef": {"target": {"history": {"totalCount": 5}}}}},
        ]
        called = []

        def fake_repo_loc(owner, repo_name, *_args):
            called.append(f"{owner}/{repo_name}")
            return (50, 10, 2)

        result = today.cache_builder(edges, 2, False, repo_loc_fn=fake_repo_loc)
        self.assertEqual(called, [repo_b])
        self.assertEqual(result[:3], [170, 30, 140])

    def test_graphql_request_retries_transient_503_and_rejects_null_data(self):
        transient = mock.Mock(status_code=503, text="bad gateway")
        ok_resp = mock.Mock(status_code=200, json=mock.Mock(return_value={"data": {"ok": True}}))
        with mock.patch.object(today.HTTP_SESSION, "post", side_effect=[transient, ok_resp]), mock.patch.object(
            today.time, "sleep"
        ):
            data = today.graphql_request("test_op", "query {}", {})
        self.assertEqual(data, {"ok": True})

        null_resp = mock.Mock(status_code=200, json=mock.Mock(return_value={"data": None}))
        with mock.patch.object(today.HTTP_SESSION, "post", return_value=null_resp), self.assertRaises(
            RuntimeError
        ):
            today.graphql_request("test_null", "query {}", {})

        with mock.patch.object(
            today.HTTP_SESSION,
            "post",
            side_effect=requests.Timeout("timed out"),
        ), mock.patch.object(today.time, "sleep"), self.assertRaises(RuntimeError):
            today.graphql_request("test_timeout", "query {}", {})

    def test_format_age_and_compact_number_edge_cases(self):
        age_bday = today.format_age(
            datetime.datetime(2004, 11, 6),
            reference_date=datetime.date(2026, 11, 6),
        )
        self.assertEqual(age_bday, "22 years, 0 months, 0 days \U0001f382")
        self.assertEqual(today.format_compact_number(999_990), "1M")
        self.assertEqual(today.format_compact_number(1500, suffix_k="k"), "1.5k")

    def test_iterative_loc_handles_over_1200_pages_without_recursion_error(self):
        pages = [
            {
                "repository": {
                    "defaultBranchRef": {
                        "target": {
                            "history": {
                                "edges": [
                                    {
                                        "node": {
                                            "author": {"user": {"id": "owner-id"}},
                                            "additions": 1,
                                            "deletions": 0,
                                        }
                                    }
                                ],
                                "pageInfo": {
                                    "hasNextPage": i < 1199,
                                    "endCursor": f"cur-{i}",
                                },
                            }
                        }
                    }
                }
            }
            for i in range(1200)
        ]
        with mock.patch.object(today, "graphql_request", side_effect=pages):
            add, dele, commits = today.recursive_loc("diogoslsceno", "huge", [], [])
        self.assertEqual((add, dele, commits), (1200, 0, 1200))

    def test_no_em_dash_in_code_or_svgs(self):
        for rel in (
            "profile_theme.py",
            "profile_cards.py",
            "today.py",
            "generate_readme.py",
            "pyproject.toml",
            "docs/DESIGN.md",
            "docs/CONTEXT.md",
            "tests/test_security_and_reliability.py",
            "stats_dark.svg",
            "stats_light.svg",
            "langs_dark.svg",
            "langs_light.svg",
        ):
            with self.subTest(file=rel):
                self.assertNotIn("\u2014", Path(rel).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
