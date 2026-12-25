"""Unified diff parsing with exact new side line numbers.

Position accuracy is the whole point of a review comment, so every added
line carries the line number it will have after the change lands.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class ChangedFile:
    path: str
    added: list = field(default_factory=list)  # list of (line_number, text)
    removed_count: int = 0
    is_new: bool = False
    is_deleted: bool = False
    is_binary: bool = False

    @property
    def added_count(self) -> int:
        return len(self.added)


def _clean_path(raw: str) -> str:
    raw = raw.strip().split("\t")[0]
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    return raw


def parse_diff(text: str) -> list:
    files = []
    current = None
    new_line = 0
    in_hunk = False
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            parts = raw.split()
            path = _clean_path(parts[-1]) if parts else ""
            current = ChangedFile(path=path)
            files.append(current)
            in_hunk = False
            continue
        if current is None:
            if raw.startswith("+++ "):
                current = ChangedFile(path=_clean_path(raw[4:]))
                files.append(current)
            continue
        if raw.startswith("new file"):
            current.is_new = True
            continue
        if raw.startswith("deleted file"):
            current.is_deleted = True
            continue
        if raw.startswith("Binary files"):
            current.is_binary = True
            continue
        if raw.startswith("+++ "):
            target = _clean_path(raw[4:])
            if target != "/dev/null":
                current.path = target
            continue
        if raw.startswith("--- "):
            continue
        match = HUNK.match(raw)
        if match:
            new_line = int(match.group(1))
            in_hunk = True
            continue
        if not in_hunk:
            continue
        if raw.startswith("+"):
            current.added.append((new_line, raw[1:]))
            new_line += 1
        elif raw.startswith("-"):
            current.removed_count += 1
        elif raw.startswith("\\"):
            continue
        else:
            new_line += 1
    return [f for f in files if f.path]
