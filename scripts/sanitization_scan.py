#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Sanitization scan for repositories that publish to GitHub.

Scans a folder for internal links, internal host names, real account IDs,
private key material and missing license headers. The scan is read-only.

Usage:
    python sanitization_scan.py <folder> [--no-headers] [--json]

Exit codes:
    0  no findings
    1  one or more findings
    2  usage error
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Folders and files that are never scanned.
SKIP_DIRS = {".git", "node_modules", "cdk.out", "__pycache__", ".venv",
             "venv", ".aws-sam", "dist", "build", ".holmes"}
SKIP_FILES = {"package-lock.json", "cdk.context.json"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf",
              ".zip", ".gz", ".gpg", ".pyc", ".whl", ".drawio"}

# Placeholder account IDs that are allowed in public files.
# 111122223333 is the standard example account. 444455556666 is the standard
# second account for cross-account examples (server account and data lake
# account, or caller account and remote account).
ALLOWED_ACCOUNT_IDS = {"111122223333", "444455556666", "123456789012",
                       "000000000000"}

# A line that holds this marker is skipped. Use it only for confirmed
# false positives, for example a secret NAME that is not a secret value.
IGNORE_MARKER = "sanitize-ignore"

# Each rule: (rule id, description, compiled regex)
# Internal host and tool names are NOT listed here, because this file ships
# in public repositories. They load from a rules file kept outside the repo.
RULES = [
    ("email-alias",
     "Amazon email address",
     re.compile(r"(?i)\b[\w.+-]+@amazon\.com\b")),
    ("account-id",
     "12-digit AWS account ID (not an allowed placeholder)",
     re.compile(r"(?<![\w.-])(\d{12})(?![\w.-])")),
    ("arn-account",
     "ARN with an account ID that is not a placeholder",
     re.compile(r"arn:aws[\w-]*:[\w-]*:[\w-]*:(\d{12}):")),
    ("access-key",
     "AWS access key ID",
     re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("private-key",
     "Private key block",
     re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("secret-assignment",
     "Hard-coded secret value",
     re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b"
                r"\s*[:=]\s*['\"][^'\"\s<>$\{]{8,}['\"]")),
]


def load_extra_rules(path: str) -> int:
    """Append rules from a JSON file kept outside the repository."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for r in data["rules"]:
        RULES.append((r["id"], r["description"], re.compile(r["regex"])))
    return len(data["rules"])

HEADER_COPYRIGHT = "Copyright Amazon.com, Inc. or its affiliates"
HEADER_SPDX = "SPDX-License-Identifier: MIT-0"
# Same scope as add_headers.py: tracked source files, plus README.md.
# Other Markdown files and .toml files are not checked.
HEADER_EXT = {".ts", ".js", ".mjs", ".cjs", ".tsx", ".py", ".sh", ".ps1",
              ".psm1", ".yaml", ".yml"}
HEADER_WINDOW = 2000  # bytes; generated files can carry a banner first

# Standard public open source contacts that are allowed in public files.
ALLOWED_EMAILS = {"opensource-codeofconduct@amazon.com",
                  "aws-security@amazon.com"}


def iter_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.name in SKIP_FILES or path.suffix.lower() in BINARY_EXT:
            continue
        yield path


def scan_text(path: Path, root: Path, findings: list):
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (UnicodeDecodeError, OSError):
        return
    rel = path.relative_to(root).as_posix()
    for lineno, line in enumerate(text.splitlines(), start=1):
        if IGNORE_MARKER in line:
            continue
        for rule_id, desc, rx in RULES:
            for m in rx.finditer(line):
                if rule_id == "email-alias" and \
                        m.group(0).lower() in ALLOWED_EMAILS:
                    continue
                if rule_id in ("account-id", "arn-account"):
                    acct = m.group(1)
                    if acct in ALLOWED_ACCOUNT_IDS:
                        continue
                    # Skip 12-digit runs that are timestamps or counters.
                    if rule_id == "account-id" and not _looks_like_account(
                            line, m):
                        continue
                findings.append({
                    "file": rel, "line": lineno, "rule": rule_id,
                    "description": desc, "match": m.group(0)[:80]})


def _looks_like_account(line: str, m) -> bool:
    """Treat a bare 12-digit number as an account ID only with context."""
    ctx = line[max(0, m.start() - 40):m.end() + 40].lower()
    return any(k in ctx for k in ("account", "acct", "arn:", "profile",
                                  "--role", "aws_account", "owner"))


def tracked_files(root: Path):
    """Return the set of git-tracked paths, or None when not a git repo."""
    if not (root / ".git").exists():
        return None
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files"],
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return {(root / rel).resolve() for rel in out.stdout.splitlines()}


def check_header(path: Path, root: Path, findings: list, tracked):
    name = path.name
    is_readme = name.lower() == "readme.md" and path.parent == root
    if path.suffix.lower() not in HEADER_EXT and not is_readme:
        return
    if name.endswith(".d.ts"):
        return
    if tracked is not None and path.resolve() not in tracked:
        return
    try:
        head = path.read_bytes()[:HEADER_WINDOW].decode("utf-8", "ignore")
    except OSError:
        return
    if HEADER_COPYRIGHT not in head or HEADER_SPDX not in head:
        findings.append({
            "file": path.relative_to(root).as_posix(), "line": 1,
            "rule": "missing-header",
            "description": "Missing copyright line or SPDX MIT-0 line",
            "match": ""})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder")
    ap.add_argument("--no-headers", action="store_true",
                    help="skip the license header check")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--allow-account", action="append", default=[],
                    help="extra placeholder account ID to allow (repeatable)")
    ap.add_argument("--allow-email", action="append", default=[],
                    help="extra public email address to allow (repeatable)")
    ap.add_argument("--rules",
                    default=os.environ.get("SANITIZE_RULES", ""),
                    help="JSON file with extra internal rules, kept outside "
                         "the repository (default: SANITIZE_RULES variable)")
    args = ap.parse_args()
    ALLOWED_ACCOUNT_IDS.update(args.allow_account)
    ALLOWED_EMAILS.update(e.lower() for e in args.allow_email)

    if args.rules:
        try:
            n = load_extra_rules(args.rules)
        except (OSError, ValueError, KeyError, re.error) as exc:
            print(f"Cannot load rules file: {exc}", file=sys.stderr)
            return 2
        print(f"Loaded {n} internal rules from the rules file.",
              file=sys.stderr)
    else:
        print("NOTICE: no internal rules file loaded. Internal link, tool "
              "and host name checks are skipped. Set SANITIZE_RULES.",
              file=sys.stderr)

    root = Path(args.folder).resolve()
    if not root.is_dir():
        print(f"Not a folder: {root}", file=sys.stderr)
        return 2

    tracked = tracked_files(root)
    findings: list = []
    for path in iter_files(root):
        scan_text(path, root, findings)
        if not args.no_headers:
            check_header(path, root, findings, tracked)

    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            print(f"{f['file']}:{f['line']}: [{f['rule']}] "
                  f"{f['description']}: {f['match']}")
        by_rule: dict = {}
        for f in findings:
            by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
        print(f"\nScanned: {root}")
        print(f"Findings: {len(findings)}")
        for rule, n in sorted(by_rule.items()):
            print(f"  {rule}: {n}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
