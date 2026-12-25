# ReviewForge

Deterministic code review with exact line comments, full file coverage, and an agent ready brief. Built by Aryanmouli Cherupalli.

ReviewForge reads a change the way a careful reviewer does. Deterministic code owns the parts that must never drift: which files get reviewed, which rules apply to each file, and the exact line every comment points at. A reflection pass then rechecks each comment against its context before anything is reported. No model is required, so the same change always earns the same review, in milliseconds, fully offline.

## Why this exists

General purpose agents reviewing code tend to skip files in large changes, point at the wrong line, and vary in quality from run to run. ReviewForge fixes the process first. Every changed file is either reviewed or skipped with a stated reason. Every comment carries the line number it will have after the change lands. Rules are matched to each file by language, so attention stays focused and noise stays out.

## What it does

1. File selection with coverage. Binary files, lock files, deleted files, and config excluded paths are skipped with a reason. Everything else is reviewed, and the report proves it with counts.
2. Smart bundling. Locale siblings and same stem files share one review bundle key, so related files are read together.
3. Language matched rules. Sixteen built in rules cover SQL built by string joining, raw HTML writes, unchecked null chains, shared mutable state, swallowed errors, dynamic code execution, shell commands from joined text, debug output, unfinished markers, blocking waits, floating point money, weak random for secrets, secret equality checks, very long lines, wildcard imports, and network calls without a timeout.
4. Exact positioning. The diff parser tracks new side line numbers through hunks, removals, and context, so a comment never drifts.
5. Reflection. Matches inside comments are dropped, findings in test code drop one severity step with the reason stated, and sample code is marked medium confidence.
6. Agent brief. One command prints a delegation packet with the pinned file list, the rules matched per file, every comment at its exact line, and the diff itself, ready for a coding agent to fix or dismiss with reasons.
7. Reports everywhere. Text for the terminal, JSON for tools, Markdown for pull requests, and a standalone HTML page for sharing. Exit codes gate CI at the severity you choose.

## Quick start

Run the built in sample change:

```bash
python3 -m reviewforge demo
```

Review a diff file, staged changes, or a branch range:

```bash
python3 -m reviewforge review --diff examples/sample.diff
python3 -m reviewforge review --staged
python3 -m reviewforge review --base main
git diff | python3 -m reviewforge review
```

Review whole files or folders when there is no meaningful diff:

```bash
python3 -m reviewforge scan src/ web/profile.js
```

Hand the findings to a coding agent:

```bash
python3 -m reviewforge brief --diff examples/sample.diff --output brief.json
```

List the rule set, or write a Markdown report and fail CI on high findings:

```bash
python3 -m reviewforge rules
python3 -m reviewforge review --base main --format markdown --output review.md --fail-on high
```

## Configuration

Pass a JSON config to disable rules or exclude paths:

```json
{
  "disable": ["RF008", "RF014"],
  "exclude": ["vendor/*", "generated/*"]
}
```

```bash
python3 -m reviewforge review --diff change.diff --config reviewforge.json
```

## Library use

```python
from reviewforge import review_diff, agent_brief

review = review_diff(open("change.diff").read())
print(review.verdict, review.counts, review.coverage)
for comment in review.comments:
    print(comment.path, comment.line, comment.severity, comment.title)
packet = agent_brief(review)
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Design notes

ReviewForge is original work by Aryanmouli Cherupalli. It has no third party dependencies and runs on Python 3.9 or newer. The deterministic layer is deliberately small and readable: every rule is plain data you can audit, disable, or extend, and every verdict can be traced back to a line you can open.

## License

MIT. Copyright (c) Aryanmouli Cherupalli. See the LICENSE file.
