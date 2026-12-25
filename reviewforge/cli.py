"""Command line entry point for ReviewForge."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import report as report_module
from .engine import agent_brief, load_config, review_diff, review_paths
from .rules import RULES, SEVERITY_RANK

DEMO_DIFF = """diff --git a/app/users.py b/app/users.py
--- a/app/users.py
+++ b/app/users.py
@@ -10,3 +10,8 @@ def find_user(conn, name):
     cursor = conn.cursor()
+    query = "SELECT * FROM users WHERE name = '" + name + "'"
+    cursor.execute(query)
+    print("lookup done", name)
+    # TODO add pagination before launch
     return cursor.fetchone()
diff --git a/web/profile.js b/web/profile.js
--- a/web/profile.js
+++ b/web/profile.js
@@ -4,2 +4,4 @@ function show(user) {
   const box = document.getElementById("profile");
+  box.innerHTML = user.bio;
 }
"""


def _emit(review, fmt, output):
    writers = {"text": report_module.to_text, "json": report_module.to_json,
               "markdown": report_module.to_markdown, "html": report_module.to_html}
    text = writers[fmt](review)
    if output:
        with open(output, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("Wrote " + output)
    else:
        sys.stdout.write(text)


def _exit_code(review, fail_on):
    if fail_on == "never":
        return 0
    worst = review.worst()
    if worst is None:
        return 0
    return 1 if SEVERITY_RANK[worst] >= SEVERITY_RANK[fail_on] else 0


def _git_diff(args):
    command = ["git", "diff"]
    if args.staged:
        command.append("--cached")
    if args.base:
        command.append(args.base + "...HEAD")
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit("git diff failed: " + result.stderr.strip())
    return result.stdout


def build_parser():
    parser = argparse.ArgumentParser(
        prog="reviewforge",
        description="Deterministic code review with exact line comments, "
                    "full file coverage, and an agent ready brief.")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="review a diff file, stdin, or git changes")
    review.add_argument("--diff", help="path to a unified diff file")
    review.add_argument("--base", help="git base ref to diff against HEAD")
    review.add_argument("--staged", action="store_true", help="review staged git changes")
    review.add_argument("--config", help="JSON config with disable and exclude lists")
    review.add_argument("--format", choices=("text", "json", "markdown", "html"),
                        default="text")
    review.add_argument("--output", help="write the report to this file")
    review.add_argument("--fail-on", choices=("critical", "high", "medium",
                                               "low", "info", "never"),
                        default="high")

    scan = sub.add_parser("scan", help="review whole files or folders")
    scan.add_argument("paths", nargs="+")
    scan.add_argument("--config", help="JSON config with disable and exclude lists")
    scan.add_argument("--format", choices=("text", "json", "markdown", "html"),
                      default="text")
    scan.add_argument("--output", help="write the report to this file")
    scan.add_argument("--fail-on", choices=("critical", "high", "medium",
                                             "low", "info", "never"),
                      default="high")

    brief = sub.add_parser("brief", help="print an agent delegation packet as JSON")
    brief.add_argument("--diff", help="path to a unified diff file")
    brief.add_argument("--config", help="JSON config with disable and exclude lists")
    brief.add_argument("--output", help="write the packet to this file")

    sub.add_parser("rules", help="list every built in rule")
    sub.add_parser("demo", help="review a small built in sample change")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "rules":
        for rule in RULES:
            print("%s [%s] %s (%s) for %s" % (
                rule.rule_id, rule.severity, rule.title, rule.category,
                ", ".join(rule.languages)))
        return 0
    if args.command == "demo":
        review = review_diff(DEMO_DIFF)
        _emit(review, "text", None)
        return 0
    config = load_config(getattr(args, "config", None))
    if args.command == "scan":
        review = review_paths(args.paths, config)
        _emit(review, args.format, args.output)
        return _exit_code(review, args.fail_on)
    if getattr(args, "diff", None):
        with open(args.diff, encoding="utf-8") as handle:
            diff_text = handle.read()
    elif args.command == "review" and (args.base or args.staged):
        diff_text = _git_diff(args)
    elif not sys.stdin.isatty():
        diff_text = sys.stdin.read()
    else:
        raise SystemExit("Give --diff, --base, --staged, or pipe a diff on stdin.")
    review = review_diff(diff_text, config)
    if args.command == "brief":
        text = json.dumps(agent_brief(review, diff_text), indent=2) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(text)
            print("Wrote " + args.output)
        else:
            sys.stdout.write(text)
        return 0
    _emit(review, args.format, args.output)
    return _exit_code(review, args.fail_on)


if __name__ == "__main__":
    raise SystemExit(main())
