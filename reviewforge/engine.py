"""The review engine: selection, bundling, rules, reflection, coverage.

Deterministic code owns the parts that must never drift: which files are
reviewed, which rules apply to each file, and the exact line every
comment points at. A reflection pass then rechecks each comment against
its context before anything is reported.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from dataclasses import asdict, dataclass, field

from .diffparse import parse_diff
from .rules import SEVERITIES, SEVERITY_RANK, language_of, rules_for

SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf",
                 ".zip", ".gz", ".woff", ".woff2", ".mp4", ".lock")
SKIP_NAMES = ("package-lock.json", "yarn.lock", "poetry.lock", "Cargo.lock")
COMMENT_PREFIXES = ("#", "//", "/*", "*", "<!--", "--")
TEST_MARKERS = ("test_", "_test.", "/tests/", "tests/", ".spec.", ".test.", "conftest")


@dataclass
class Comment:
    path: str
    line: int
    rule_id: str
    title: str
    severity: str
    category: str
    message: str
    suggestion: str
    snippet: str
    confidence: str = "high"

    def to_dict(self):
        return asdict(self)


@dataclass
class FileReport:
    path: str
    language: str
    status: str  # reviewed or skipped
    reason: str = ""
    lines_reviewed: int = 0
    rules_applied: list = field(default_factory=list)
    bundle: str = ""


@dataclass
class Review:
    comments: list = field(default_factory=list)
    files: list = field(default_factory=list)

    @property
    def counts(self):
        result = {name: 0 for name in SEVERITIES}
        for comment in self.comments:
            result[comment.severity] += 1
        return result

    @property
    def verdict(self):
        counts = self.counts
        if counts["critical"] or counts["high"]:
            return "changes requested"
        if counts["medium"]:
            return "review the medium findings"
        return "looks good"

    @property
    def coverage(self):
        total = len(self.files)
        reviewed = sum(1 for f in self.files if f.status == "reviewed")
        return {"files_total": total, "files_reviewed": reviewed,
                "files_skipped": total - reviewed}

    def worst(self):
        if not self.comments:
            return None
        return max(self.comments, key=lambda c: SEVERITY_RANK[c.severity]).severity

    def to_dict(self):
        return {
            "verdict": self.verdict,
            "counts": self.counts,
            "coverage": self.coverage,
            "files": [asdict(f) for f in self.files],
            "comments": [c.to_dict() for c in self.comments],
        }


def load_config(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object")
    return data


def skip_reason(path, config):
    name = os.path.basename(path)
    if name in SKIP_NAMES or path.lower().endswith(SKIP_SUFFIXES):
        return "generated or binary file"
    for pattern in config.get("exclude", []):
        if fnmatch.fnmatch(path, pattern):
            return "excluded by config pattern " + pattern
    return ""


def bundle_key(path):
    """Group locale siblings and same stem files into one review unit."""
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"(_|-)(en|es|fr|de|hi|te|zh|ja|ko)$", "", stem)
    return os.path.join(os.path.dirname(path), stem)


def _is_comment(line):
    return line.strip().startswith(COMMENT_PREFIXES)


def _is_test(path):
    lowered = path.lower()
    return any(marker in lowered for marker in TEST_MARKERS)


def _downgrade(severity):
    rank = max(0, SEVERITY_RANK[severity] - 1)
    return SEVERITIES[rank]


def reflect(comment):
    """Recheck one comment against its context. Returns it or None."""
    if _is_comment(comment.snippet) and comment.rule_id != "RF009":
        return None
    if _is_test(comment.path) and comment.severity in ("critical", "high", "medium"):
        comment.severity = _downgrade(comment.severity)
        comment.confidence = "medium"
        comment.message += " Found in test code, so severity is lowered one step."
    if "example" in comment.path.lower() or "sample" in comment.path.lower():
        comment.confidence = "medium"
    return comment


def review_lines(path, numbered_lines, config=None):
    config = config or {}
    language = language_of(path)
    applied = rules_for(language, config.get("disable", []))
    comments = []
    for line_number, text in numbered_lines:
        for rule in applied:
            if rule.match(text):
                comment = Comment(
                    path=path, line=line_number, rule_id=rule.rule_id,
                    title=rule.title, severity=rule.severity,
                    category=rule.category, message=rule.message,
                    suggestion=rule.suggestion, snippet=text.strip()[:160],
                )
                kept = reflect(comment)
                if kept is not None:
                    comments.append(kept)
    comments.sort(key=lambda c: (-SEVERITY_RANK[c.severity], c.path, c.line))
    return comments, [r.rule_id for r in applied]


def review_diff(text, config=None):
    config = config or {}
    review = Review()
    for changed in parse_diff(text):
        language = language_of(changed.path)
        reason = ""
        if changed.is_deleted:
            reason = "file deleted in this change"
        elif changed.is_binary:
            reason = "binary file"
        else:
            reason = skip_reason(changed.path, config)
        if reason:
            review.files.append(FileReport(changed.path, language, "skipped", reason,
                                           bundle=bundle_key(changed.path)))
            continue
        comments, applied = review_lines(changed.path, changed.added, config)
        review.comments.extend(comments)
        review.files.append(FileReport(
            changed.path, language, "reviewed", "", changed.added_count,
            applied, bundle_key(changed.path)))
    review.comments.sort(key=lambda c: (-SEVERITY_RANK[c.severity], c.path, c.line))
    return review


def review_paths(paths, config=None):
    config = config or {}
    review = Review()
    expanded = []
    for path in paths:
        if os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
                for name in sorted(names):
                    expanded.append(os.path.join(root, name))
        else:
            expanded.append(path)
    for path in expanded:
        language = language_of(path)
        reason = skip_reason(path, config)
        if reason:
            review.files.append(FileReport(path, language, "skipped", reason,
                                           bundle=bundle_key(path)))
            continue
        try:
            with open(path, encoding="utf-8", errors="strict") as handle:
                lines = handle.read().splitlines()
        except (OSError, UnicodeDecodeError) as error:
            review.files.append(FileReport(path, language, "skipped",
                                           "unreadable: " + type(error).__name__,
                                           bundle=bundle_key(path)))
            continue
        numbered = list(enumerate(lines, start=1))
        comments, applied = review_lines(path, numbered, config)
        review.comments.extend(comments)
        review.files.append(FileReport(path, language, "reviewed", "",
                                       len(lines), applied, bundle_key(path)))
    review.comments.sort(key=lambda c: (-SEVERITY_RANK[c.severity], c.path, c.line))
    return review


def agent_brief(review, diff_text=""):
    """A delegation packet a coding agent can act on without guessing.

    It pins the file list, the rules matched per file, and every comment
    at its exact line, then asks for a fix or a reasoned dismissal.
    """
    return {
        "task": "Work through each review comment at its exact line. Fix "
                "the code, or reply with a concrete reason the comment "
                "does not apply. Do not move a comment to a different line.",
        "verdict": review.verdict,
        "coverage": review.coverage,
        "files": [asdict(f) for f in review.files],
        "comments": [c.to_dict() for c in review.comments],
        "diff": diff_text,
    }
