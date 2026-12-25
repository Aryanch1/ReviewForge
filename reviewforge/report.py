"""Report writers: text for the terminal, JSON for tools, Markdown for
pull requests, and a small standalone HTML page for sharing."""
from __future__ import annotations

import html
import json


def to_text(review):
    lines = []
    counts = review.counts
    coverage = review.coverage
    lines.append("ReviewForge verdict: " + review.verdict)
    lines.append("Files: {files_reviewed} reviewed, {files_skipped} skipped, "
                 "{files_total} total".format(**coverage))
    lines.append("Findings: " + ", ".join(
        "%s %d" % (name, counts[name]) for name in
        ("critical", "high", "medium", "low", "info")))
    for f in review.files:
        if f.status == "skipped":
            lines.append("  skipped %s (%s)" % (f.path, f.reason))
    if not review.comments:
        lines.append("")
        lines.append("No comments. Every reviewed line passed the rule set.")
        return "\n".join(lines) + "\n"
    current = None
    for c in review.comments:
        if c.path != current:
            current = c.path
            lines.append("")
            lines.append(current)
        lines.append("  line %d [%s] %s %s" % (c.line, c.severity, c.rule_id, c.title))
        lines.append("    " + c.snippet)
        lines.append("    " + c.message)
        lines.append("    Fix: " + c.suggestion)
    return "\n".join(lines) + "\n"


def to_json(review):
    return json.dumps(review.to_dict(), indent=2) + "\n"


def to_markdown(review):
    counts = review.counts
    coverage = review.coverage
    lines = ["# ReviewForge report", "",
             "Verdict: **%s**" % review.verdict, "",
             "Files reviewed: %d of %d. Findings: %s." % (
                 coverage["files_reviewed"], coverage["files_total"],
                 ", ".join("%s %d" % (k, counts[k]) for k in
                           ("critical", "high", "medium", "low", "info"))), ""]
    if not review.comments:
        lines.append("No comments. Every reviewed line passed the rule set.")
        return "\n".join(lines) + "\n"
    lines += ["| Severity | Location | Rule | Finding |",
              "| --- | --- | --- | --- |"]
    for c in review.comments:
        lines.append("| %s | %s line %d | %s | %s |" % (
            c.severity, c.path, c.line, c.rule_id, c.title))
    lines.append("")
    for c in review.comments:
        lines += ["## %s line %d: %s" % (c.path, c.line, c.title), "",
                  "`%s`" % c.snippet, "", c.message, "",
                  "Fix: " + c.suggestion, ""]
    return "\n".join(lines)


def to_html(review):
    rows = []
    for c in review.comments:
        rows.append(
            "<tr><td class='sev %s'>%s</td><td>%s line %d</td><td>%s</td>"
            "<td><strong>%s</strong><br>%s<br><em>Fix: %s</em></td></tr>" % (
                html.escape(c.severity), html.escape(c.severity),
                html.escape(c.path), c.line, html.escape(c.rule_id),
                html.escape(c.title), html.escape(c.message),
                html.escape(c.suggestion)))
    body = "\n".join(rows) or "<tr><td colspan='4'>No comments.</td></tr>"
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>ReviewForge report</title>
<style>
body{font-family:system-ui,sans-serif;margin:2rem;color:#17202a;background:#f7f9fb}
table{border-collapse:collapse;width:100%%;background:#fff}
td,th{border:1px solid #d5dde5;padding:.55rem;text-align:left;vertical-align:top}
.sev{font-weight:700;text-transform:uppercase}
.critical{color:#b00020}.high{color:#d35400}.medium{color:#9a6b00}
.low{color:#2563eb}.info{color:#5b6b7a}
</style></head><body>
<h1>ReviewForge report</h1>
<p>Verdict: <strong>%s</strong>. Files reviewed: %d of %d.</p>
<table><tr><th>Severity</th><th>Location</th><th>Rule</th><th>Finding</th></tr>
%s
</table></body></html>
""" % (html.escape(review.verdict), review.coverage["files_reviewed"],
       review.coverage["files_total"], body)
