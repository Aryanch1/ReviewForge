import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from reviewforge import RULES, agent_brief, parse_diff, review_diff, review_paths
from reviewforge.cli import DEMO_DIFF, main
from reviewforge.engine import bundle_key, reflect, review_lines
from reviewforge.report import to_html, to_json, to_markdown, to_text
from reviewforge.rules import language_of, rule_by_id, rules_for


class DiffParseTests(unittest.TestCase):
    def test_added_lines_carry_new_side_numbers(self):
        files = parse_diff(DEMO_DIFF)
        self.assertEqual([f.path for f in files],
                         ["app/users.py", "web/profile.js"])
        self.assertEqual(files[0].added[0][0], 11)
        self.assertEqual(files[1].added[0][0], 5)

    def test_binary_and_deleted_files_are_marked(self):
        diff = ("diff --git a/logo.png b/logo.png\n"
                "Binary files a/logo.png and b/logo.png differ\n"
                "diff --git a/old.py b/old.py\n"
                "deleted file mode 100644\n--- a/old.py\n+++ /dev/null\n"
                "@@ -1,1 +0,0 @@\n-print(1)\n")
        files = parse_diff(diff)
        self.assertTrue(files[0].is_binary)
        self.assertTrue(files[1].is_deleted)

    def test_removed_lines_do_not_shift_numbers(self):
        diff = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
                "@@ -1,3 +1,3 @@\n keep\n-gone\n+print('x')\n tail\n")
        files = parse_diff(diff)
        self.assertEqual(files[0].added, [(2, "print('x')")])
        self.assertEqual(files[0].removed_count, 1)


class RuleTests(unittest.TestCase):
    def test_sixteen_rules_with_unique_ids(self):
        self.assertEqual(len(RULES), 16)
        self.assertEqual(len({r.rule_id for r in RULES}), 16)

    def test_language_detection(self):
        self.assertEqual(language_of("src/App.java"), "java")
        self.assertEqual(language_of("web/view.tsx"), "typescript")
        self.assertEqual(language_of("notes.txt"), "text")

    def test_rules_matched_per_language(self):
        python_ids = {r.rule_id for r in rules_for("python")}
        self.assertIn("RF001", python_ids)
        self.assertNotIn("RF002", python_ids)
        self.assertIn("RF002", {r.rule_id for r in rules_for("javascript")})

    def test_disabled_rules_are_dropped(self):
        ids = {r.rule_id for r in rules_for("python", disabled=["RF001"])}
        self.assertNotIn("RF001", ids)

    def test_rule_lookup(self):
        self.assertEqual(rule_by_id("RF002").title, "Raw HTML written to the page")
        self.assertIsNone(rule_by_id("RF999"))


class ReviewTests(unittest.TestCase):
    def test_demo_finds_sql_xss_debug_and_todo(self):
        review = review_diff(DEMO_DIFF)
        found = {c.rule_id for c in review.comments}
        self.assertTrue({"RF001", "RF002", "RF008", "RF009"} <= found)
        self.assertEqual(review.verdict, "changes requested")

    def test_comment_lines_are_exact(self):
        review = review_diff(DEMO_DIFF)
        sql = [c for c in review.comments if c.rule_id == "RF001"][0]
        self.assertEqual((sql.path, sql.line), ("app/users.py", 11))
        xss = [c for c in review.comments if c.rule_id == "RF002"][0]
        self.assertEqual((xss.path, xss.line), ("web/profile.js", 5))

    def test_coverage_counts_every_file(self):
        review = review_diff(DEMO_DIFF)
        self.assertEqual(review.coverage["files_total"], 2)
        self.assertEqual(review.coverage["files_reviewed"], 2)

    def test_skipped_files_keep_a_reason(self):
        diff = ("diff --git a/logo.png b/logo.png\n"
                "Binary files a/logo.png and b/logo.png differ\n")
        review = review_diff(diff)
        self.assertEqual(review.files[0].status, "skipped")
        self.assertIn("binary", review.files[0].reason)

    def test_comment_only_matches_are_reflected_away(self):
        comments, _ = review_lines("a.py", [(1, "# print('just a note')")])
        self.assertEqual(comments, [])

    def test_todo_in_comment_still_reports(self):
        comments, _ = review_lines("a.py", [(3, "# TODO wire the cache")])
        self.assertEqual([c.rule_id for c in comments], ["RF009"])

    def test_test_code_severity_drops_one_step(self):
        comments, _ = review_lines(
            "tests/test_users.py",
            [(1, 'q = "SELECT * FROM t WHERE x = \'" + name + "\'"')])
        sql = [c for c in comments if c.rule_id == "RF001"][0]
        self.assertEqual(sql.severity, "high")
        self.assertEqual(sql.confidence, "medium")

    def test_clean_code_gets_no_comments(self):
        path = os.path.join(os.path.dirname(__file__), "..", "examples", "clean.py")
        review = review_paths([path])
        self.assertEqual(review.comments, [])
        self.assertEqual(review.verdict, "looks good")

    def test_config_exclude_and_disable(self):
        config = {"disable": ["RF008"], "exclude": ["web/*"]}
        review = review_diff(DEMO_DIFF, config)
        self.assertNotIn("RF008", {c.rule_id for c in review.comments})
        skipped = [f for f in review.files if f.status == "skipped"]
        self.assertEqual(skipped[0].path, "web/profile.js")

    def test_bundle_groups_locale_siblings(self):
        self.assertEqual(bundle_key("i18n/messages_en.properties"),
                         bundle_key("i18n/messages_hi.properties"))

    def test_counts_and_worst(self):
        review = review_diff(DEMO_DIFF)
        self.assertGreaterEqual(review.counts["critical"], 1)
        self.assertEqual(review.worst(), "critical")

    def test_scan_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "bad.py"), "w") as handle:
                handle.write("eval(user_input)\n")
            review = review_paths([folder])
        self.assertIn("RF006", {c.rule_id for c in review.comments})


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.review = review_diff(DEMO_DIFF)

    def test_text_report_names_verdict_and_lines(self):
        text = to_text(self.review)
        self.assertIn("changes requested", text)
        self.assertIn("line 11", text)

    def test_json_report_round_trips(self):
        data = json.loads(to_json(self.review))
        self.assertEqual(data["coverage"]["files_total"], 2)
        self.assertTrue(data["comments"])

    def test_markdown_report_has_table(self):
        self.assertIn("| Severity |", to_markdown(self.review))

    def test_html_report_escapes_snippets(self):
        page = to_html(self.review)
        self.assertIn("<table>", page)
        self.assertNotIn("<script>", page)

    def test_agent_brief_pins_files_and_comments(self):
        brief = agent_brief(self.review, DEMO_DIFF)
        self.assertEqual(len(brief["files"]), 2)
        self.assertTrue(brief["comments"])
        self.assertIn("exact line", brief["task"])


class CliTests(unittest.TestCase):
    def test_demo_and_rules_commands(self):
        self.assertEqual(main(["demo"]), 0)
        self.assertEqual(main(["rules"]), 0)

    def test_review_exit_code_fails_on_high(self):
        with tempfile.NamedTemporaryFile("w", suffix=".diff", delete=False) as handle:
            handle.write(DEMO_DIFF)
            path = handle.name
        try:
            self.assertEqual(main(["review", "--diff", path]), 1)
            self.assertEqual(
                main(["review", "--diff", path, "--fail-on", "never"]), 0)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
