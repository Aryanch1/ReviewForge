"""Deterministic review rules for ReviewForge.

Every rule is plain data: a pattern, the languages it applies to, a
severity, and the words a reviewer would leave on the line. Rules never
call a model, so the same input always produces the same comments.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SEVERITIES = ("info", "low", "medium", "high", "critical")
SEVERITY_RANK = {name: index for index, name in enumerate(SEVERITIES)}

LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".go": "go",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".sql": "sql",
    ".html": "html",
}


def language_of(path: str) -> str:
    lowered = path.lower()
    for suffix, language in LANGUAGE_BY_SUFFIX.items():
        if lowered.endswith(suffix):
            return language
    return "text"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    severity: str
    category: str
    languages: tuple
    pattern: str
    message: str
    suggestion: str
    _compiled: re.Pattern = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "_compiled", re.compile(self.pattern))

    def applies_to(self, language: str) -> bool:
        return "*" in self.languages or language in self.languages

    def match(self, line: str):
        return self._compiled.search(line)


RULES = (
    Rule(
        "RF001", "SQL built by string joining", "critical", "security",
        ("python", "javascript", "typescript", "java", "go", "php", "csharp", "ruby"),
        r"(?i)\b(select|insert\s+into|update|delete\s+from)\b.*[\"']\s*(\+|%|\.format\()|\bf[\"'][^\"']*\b(select|insert|update|delete)\b|execute\s*\([^)]*(\+|%|\.format\()",
        "This query is assembled from text, so a crafted value can change what the database runs.",
        "Send values as bound parameters and keep the query text fixed.",
    ),
    Rule(
        "RF002", "Raw HTML written to the page", "high", "security",
        ("javascript", "typescript", "html"),
        r"\.(innerHTML|outerHTML)\s*=|document\.write\s*\(|dangerouslySetInnerHTML",
        "Writing raw HTML lets untrusted text become live markup in the browser.",
        "Render text through the framework escaping path, or sanitize before insertion.",
    ),
    Rule(
        "RF003", "Value used without a null check", "high", "correctness",
        ("java", "csharp", "typescript", "javascript"),
        r"\.get\(\)\s*\.|\.find\([^)]*\)\s*\.\w|!\.\w",
        "This chain assumes a value is always present. When it is absent the code fails at runtime.",
        "Check for absence first and give the empty case its own branch.",
    ),
    Rule(
        "RF004", "Shared mutable state", "medium", "concurrency",
        ("java", "csharp", "python", "go"),
        r"\b(static|shared)\b[^=;]*=\s*(new\s+(HashMap|ArrayList|HashSet)|dict\(\)|\[\]|\{\})|^\s*class\s+\w+.*\n?\s*\w+\s*=\s*(\[\]|\{\})",
        "Mutable state shared across callers invites race conditions and surprise coupling.",
        "Make it immutable, guard it with a lock, or scope it to one request.",
    ),
    Rule(
        "RF005", "Error swallowed silently", "medium", "correctness",
        ("python", "javascript", "typescript", "java", "go", "csharp"),
        r"except\s*:\s*(pass)?\s*$|catch\s*\([^)]*\)\s*\{\s*\}|except\s+Exception\s*:\s*pass",
        "Catching everything and doing nothing hides real failures from logs and callers.",
        "Catch the specific error, log it with context, and decide whether to rethrow.",
    ),
    Rule(
        "RF006", "Dynamic code execution", "critical", "security",
        ("python", "javascript", "typescript", "php", "ruby"),
        r"\b(eval|exec)\s*\(|new\s+Function\s*\(|shell_exec\s*\(",
        "Running text as code turns any tainted input into full program control.",
        "Replace it with a fixed dispatch table or a real parser.",
    ),
    Rule(
        "RF007", "Shell command from joined text", "high", "security",
        ("python", "javascript", "typescript", "go", "ruby", "php"),
        r"(os\.system|subprocess\.\w+\([^)]*shell\s*=\s*True|execSync\s*\(\s*[`\"'][^`\"']*(\$\{|\+)|popen\s*\()",
        "A shell command built from text can be redirected by a crafted argument.",
        "Pass an argument list with no shell, and validate each value.",
    ),
    Rule(
        "RF008", "Debug output left in", "low", "hygiene",
        ("python", "javascript", "typescript", "java", "go", "csharp", "ruby", "php"),
        r"^\s*(print|console\.log|System\.out\.println|fmt\.Println|puts)\s*\(",
        "Debug output in shipped code leaks detail and drowns real logs.",
        "Route it through the project logger at a debug level, or remove it.",
    ),
    Rule(
        "RF009", "Unfinished marker", "info", "hygiene",
        ("*",),
        r"\b(TODO|FIXME|XXX|HACK)\b",
        "An unfinished marker is shipping with this change.",
        "Finish it now, or link it to a tracked issue with an owner.",
    ),
    Rule(
        "RF010", "Blocking wait in request path", "medium", "performance",
        ("python", "javascript", "typescript", "java", "go"),
        r"\b(time\.sleep|Thread\.sleep|Atomics\.wait)\s*\(",
        "Sleeping inside a request path holds a worker hostage for the whole wait.",
        "Schedule the work, poll with backoff, or await a real signal.",
    ),
    Rule(
        "RF011", "Floating point money", "medium", "correctness",
        ("python", "javascript", "typescript", "java", "go", "csharp"),
        r"(?i)\b(price|amount|total|balance|cost)\b\s*[:=][^=]*\b(float|double)\b|\b(float|double)\s+(price|amount|total|balance|cost)\b",
        "Binary floating point cannot hold decimal money exactly, so totals drift.",
        "Store minor units as integers, or use a decimal type end to end.",
    ),
    Rule(
        "RF012", "Weak random for secrets", "high", "security",
        ("python", "javascript", "typescript", "java"),
        r"(?i)(token|secret|password|otp|code)\b[^=]*=\s*[^;]*(random\.|Math\.random|new\s+Random)",
        "A predictable random source makes tokens and codes guessable.",
        "Use the platform secure random generator for anything secret.",
    ),
    Rule(
        "RF013", "Equality check on a secret", "medium", "security",
        ("python", "javascript", "typescript", "java", "go"),
        r"(?i)\b(token|secret|signature|password)\b\s*(==|===|!=)|\.equals\s*\([^)]*(token|secret|signature)",
        "Plain equality leaks how much of a secret matched through timing.",
        "Compare with a constant time helper from the standard library.",
    ),
    Rule(
        "RF014", "Very long line", "info", "readability",
        ("*",),
        r"^.{161,}$",
        "This line runs past 160 characters, which slows reading and diff review.",
        "Break it at a natural seam and name the pieces.",
    ),
    Rule(
        "RF015", "Wildcard import", "low", "readability",
        ("python", "java"),
        r"^\s*from\s+[\w.]+\s+import\s+\*|^\s*import\s+[\w.]+\.\*\s*;",
        "Wildcard imports hide where names come from and break on upstream additions.",
        "Import the exact names this file uses.",
    ),
    Rule(
        "RF016", "Network call without a timeout", "medium", "reliability",
        ("python", "javascript", "typescript", "go"),
        r"requests\.(get|post|put|delete)\s*\((?![^)]*timeout)|fetch\s*\([^,)]*\)\s*$",
        "A call with no timeout can hang a worker forever on a silent peer.",
        "Set an explicit timeout and handle the timeout branch.",
    ),
)


def rules_for(language: str, disabled=()):
    disabled = set(disabled)
    return [r for r in RULES if r.rule_id not in disabled and r.applies_to(language)]


def rule_by_id(rule_id: str):
    for rule in RULES:
        if rule.rule_id == rule_id:
            return rule
    return None
