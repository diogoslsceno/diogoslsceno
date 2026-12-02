import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lxml import etree

import profile_cards
import today


class ProfileCardsTests(unittest.TestCase):
    def test_fetch_card_stats_filters_hidden_languages_and_paginates(self):
        summary_payload = {
            "user": {
                "contributionsCollection": {
                    "totalCommitContributions": 150,
                    "restrictedContributionsCount": 20,
                    "totalPullRequestReviewContributions": 1,
                    "totalRepositoriesWithContributedCommits": 3,
                },
                "pullRequests": {"totalCount": 2},
                "issues": {"totalCount": 0},
                "followers": {"totalCount": 3},
            }
        }
        page_1 = {
            "user": {
                "repositories": {
                    "nodes": [
                        {
                            "stargazerCount": 1,
                            "languages": {
                                "edges": [
                                    {"size": 300000, "node": {"name": "Jupyter Notebook", "color": "#DA5B0B"}},
                                    {"size": 1000, "node": {"name": "Python", "color": "#3572A5"}},
                                    {"size": 500, "node": {"name": "HTML", "color": "#e34c26"}},
                                ]
                            },
                        }
                    ],
                    "pageInfo": {"hasNextPage": True, "endCursor": "cursor-1"},
                }
            }
        }
        page_2 = {
            "user": {
                "repositories": {
                    "nodes": [
                        {
                            "stargazerCount": 0,
                            "languages": {
                                "edges": [
                                    {"size": 500, "node": {"name": "Python", "color": "#3572A5"}},
                                    {"size": 500, "node": {"name": "C", "color": "#555555"}},
                                ]
                            },
                        }
                    ],
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                }
            }
        }

        with mock.patch.object(
            today, "graphql_request", side_effect=[summary_payload, page_1, page_2]
        ):
            stats = profile_cards.fetch_card_stats("diogoslsceno")

        self.assertEqual(stats["commits"], 170)
        self.assertEqual(stats["prs"], 2)
        self.assertEqual(stats["issues"], 0)
        self.assertEqual(stats["contributed_to"], 3)
        self.assertEqual(stats["stars"], 1)
        names = [item["name"] for item in stats["languages"]]
        self.assertEqual(names, ["Python", "C"])
        self.assertAlmostEqual(stats["languages"][0]["pct"], 75.0)
        self.assertAlmostEqual(stats["languages"][1]["pct"], 25.0)

    def test_calculate_rank_returns_expected_grade(self):
        grade_c, pct_c = profile_cards.calculate_rank(170, 2, 0, 0, 1, 3)
        self.assertEqual(grade_c, "C")
        self.assertGreater(pct_c, 87.5)

        grade_s, pct_s = profile_cards.calculate_rank(2000, 150, 80, 40, 500, 200)
        self.assertIn(grade_s, ("S+", "S"))
        self.assertLessEqual(pct_s, 12.5)

    def test_write_cards_emits_valid_svgs_for_both_themes(self):
        sample = {
            "commits": 170,
            "prs": 2,
            "issues": 0,
            "contributed_to": 3,
            "reviews": 0,
            "stars": 1,
            "followers": 3,
            "languages": [
                {"name": "Python", "size": 52, "pct": 52.0, "color": "#3572A5"},
                {"name": "TypeScript", "size": 26, "pct": 26.0, "color": "#3178c6"},
                {"name": "C", "size": 14, "pct": 14.0, "color": "#555555"},
                {"name": "JavaScript", "size": 8, "pct": 8.0, "color": "#f1e05a"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            paths = profile_cards.write_cards(sample, base_dir=tmp)
            self.assertEqual(len(paths), 4)
            for path in paths:
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("\u2014", content)
                root = etree.fromstring(content.encode("utf-8"))
                self.assertEqual(root.get("height"), "140")

    def test_readme_and_workflow_reference_local_cards(self):
        readme = Path("README.md").read_text(encoding="utf-8")
        workflow = Path(".github/workflows/build.yaml").read_text(encoding="utf-8")
        for filename in ("stats_dark.svg", "stats_light.svg", "langs_dark.svg", "langs_light.svg"):
            self.assertIn(filename, readme)
            self.assertIn(filename, workflow)
            self.assertTrue(Path(filename).exists())
        self.assertNotIn("github-readme-stats.vercel.app", readme)

    def test_format_compact_stat(self):
        self.assertEqual(profile_cards.format_compact_stat(170), "170")
        self.assertEqual(profile_cards.format_compact_stat(1500), "1.5k")
        self.assertEqual(profile_cards.format_compact_stat(2_000_000), "2M")


if __name__ == "__main__":
    unittest.main()
