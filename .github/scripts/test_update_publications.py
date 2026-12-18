from contextlib import redirect_stdout
from datetime import date
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from update_publications import fetch, main, update


PAPER = {
    "paper_title": {"en": "An example"},
    "authors": {"en": [{"name": "First Author"}]},
    "publication_date": "2026-11-18",
    "publication_name": {"en": "Example Journal"},
    "identifiers": {"doi": ["10.1103/ABC"]},
    "volume": "8",
    "starting_page": None,
}
PREPRINT = {
    "paper_title": PAPER["paper_title"],
    "authors": PAPER["authors"],
    "publication_date": "2026-05-29",
    "see_also": [{"label": "url", "@id": "https://arxiv.org/abs/2605.30967v1"}],
}


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.posts = self.root / "_posts"
        self.posts.mkdir()
        self.page = self.root / "publications.md"
        self.page.write_text("Existing content\n")

    def test_preprint_then_journal_then_correction(self):
        other = dict(PREPRINT, identifiers={"arxiv_id": ["2601.00123"]}, see_also=[])
        self.page.write_text("- [Earlier paper](https://arxiv.org/abs/2601.00123)\n")
        update(self.root, [], [PREPRINT, other])
        self.assertIn("https://arxiv.org/abs/2605.30967)", self.page.read_text())
        self.assertEqual(len(list(self.posts.glob("2026-05-29-*.md"))), 1)
        update(self.root, [PAPER], [other])
        post, = self.posts.glob("2026-11-18-*.md")
        self.assertIn("[Example Journal](https://doi.org/10.1103/ABC)", post.read_text())
        self.assertIn("Example Journal **8** (2026)", self.page.read_text())
        corrected = dict(PAPER, starting_page="12", identifiers={"doi": ["10.1103/abc"]},
                         paper_title={"en": "An example (revised)"})
        update(self.root, [corrected], [other])
        previous = self.page.read_text()
        update(self.root, [corrected], [other])
        self.assertEqual(previous, self.page.read_text())
        self.assertIn("**8**, 12 (2026)", previous)
        self.assertEqual(len(list(self.posts.iterdir())), 2)

    def test_legacy_arxiv_link_and_no_see_also(self):
        (self.posts / "old.md").write_text(
            '---\ntitle: "New publication: Old title"\n---\n'
            '[here](https://arxiv.org/abs/arXiv:2605.30967).')
        entry = dict(PREPRINT, see_also=None, identifiers={"arxiv_id": ["arXiv:2605.30967"]})
        update(self.root, [], [entry, PREPRINT])
        self.assertEqual(self.page.read_text().count("https://arxiv.org/abs/2605.30967"), 1)
        self.assertEqual(len(list(self.posts.iterdir())), 1)

    def test_partial_date_later_completed_and_no_volume(self):
        update(self.root, [dict(PAPER, publication_date="2026-11", volume=None)], [])
        self.assertFalse(list(self.posts.iterdir()))
        self.assertIn("Example Journal (2026)", self.page.read_text())
        self.assertNotIn("null", self.page.read_text())
        update(self.root, [dict(PAPER, volume=None)], [])
        self.assertEqual(len(list(self.posts.iterdir())), 1)
        self.assertNotIn("pending", self.page.read_text())

    def test_future_news_triggers_a_change_on_publication_day(self):
        update(self.root, [PAPER], [], today=date(2026, 11, 17))
        self.assertFalse(list(self.posts.iterdir()))
        update(self.root, [PAPER], [], today=date(2026, 11, 18))
        self.assertEqual(len(list(self.posts.iterdir())), 1)

    def test_do_not_announce_existing_paper_or_suppress_for_conference(self):
        self.page.write_text("- [Old title](https://doi.org/10.1103/abc)\n")
        (self.posts / "talk.md").write_text("---\ntitle: Talk\n---\n[paper](https://arxiv.org/abs/2605.30967)")
        update(self.root, [PAPER], [PREPRINT])
        new, = self.posts.glob("2026-*.md")
        self.assertIn("New preprint", new.read_text())

    def test_fallback_language_missing_doi_and_japanese_article(self):
        japanese = {"paper_title": {"ja": "解説"}, "authors": {"ja": [{"name": "著者"}]},
                    "publication_name": {"ja": "学会誌"}, "volume": "1", "starting_page": "2",
                    "publication_date": "2025", "see_also": None}
        update(self.root, [dict(PAPER, identifiers=None, authors=japanese["authors"])], [japanese])
        self.assertIn("著者, An example, Example Journal", self.page.read_text())
        self.assertIn("著者, 解説, 学会誌 **1**, 2 (2025)", self.page.read_text())
        self.assertFalse(list(self.posts.iterdir()))

    def test_unsafe_characters_and_long_similar_titles(self):
        title = 'A "quoted" title [test] \\gamma {{ example }} ' + 'x' * 300
        item = dict(PAPER, paper_title={"en": title})
        update(self.root, [item, dict(item, identifiers={"doi": ["10.1103/B(x)"]})], [])
        self.assertNotIn("{{", self.page.read_text())
        self.assertIn("10.1103/B%28x%29", self.page.read_text())
        self.assertEqual(len(list(self.posts.iterdir())), 2)
        for post in self.posts.iterdir():
            self.assertEqual(json.loads(post.read_text().splitlines()[1][7:]), "New publication: " + title)

    def test_suspicious_data_never_replaces_page_or_creates_posts(self):
        self.page.write_text("## arXiv preprints\n\n- Existing\n")
        for entries in ([], [{}], [dict(PREPRINT, authors=None)]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                update(self.root, [PAPER], entries)
            self.assertEqual(self.page.read_text(), "## arXiv preprints\n\n- Existing\n")
            self.assertFalse(list(self.posts.iterdir()))

    @patch("update_publications.fetch")
    def test_outage_during_second_fetch(self, get):
        summary = self.root / "summary"
        get.side_effect = [[PAPER], subprocess.CalledProcessError(75, "fetch")]
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)), redirect_stdout(StringIO()) as log:
            main(self.root)
        self.assertIn("::warning::", log.getvalue())
        self.assertIn("left unchanged", summary.read_text())
        self.assertEqual(self.page.read_text(), "Existing content\n")
        self.assertFalse(list(self.posts.iterdir()))

    @patch("update_publications.fetch")
    def test_permanent_failure_still_fails_job(self, get):
        get.side_effect = subprocess.CalledProcessError(1, "fetch")
        with self.assertRaises(subprocess.CalledProcessError):
            main(self.root)


class PaginationTest(unittest.TestCase):
    @patch("update_publications.subprocess.check_output")
    def test_pagination(self, get):
        get.side_effect = [json.dumps({"total_items": 2, "items": [{"@id": i}]}) for i in (1, 2)]
        self.assertEqual(fetch("misc"), [{"@id": 1}, {"@id": 2}])
        self.assertTrue(get.call_args.args[0][-1].endswith("misc?start=2"))

    @patch("update_publications.subprocess.check_output")
    def test_reject_empty_or_inconsistent_pages(self, get):
        first = {"total_items": 2, "items": [{"@id": 1}]}
        for last in (first, {"items": []}, {"total_items": 3, "items": [{"@id": 2}]}):
            get.side_effect = [json.dumps(first), json.dumps(last)]
            with self.assertRaises(ValueError):
                fetch("misc")


if __name__ == "__main__":
    unittest.main()
