#!/usr/bin/env python3
"""no-test-erasure - a Chainguard Check that fails a pull request which
deletes, disables, or weakens tests.

It compares the pull request against its base commit and fails when:

  1. a test file is deleted;
  2. a test file keeps fewer test cases than it had;
  3. a test file gains skipped, ignored, or commented-out cases;
  4. (default: warning) a test file keeps its cases but loses assertions.

The rules are counted, not guessed: every number in the output comes from
reading the base revision and the pull request's own commit.

Environment:
  CHAINGUARD_BASE_REVISION   set by Chainguard Checks for a pull request run.
  NO_TEST_ERASURE_BASE       overrides it (for local runs).
  NO_TEST_ERASURE_ASSERTS    "warn" (default) or "fail".
"""

import argparse
import os
import re
import subprocess
import sys

# ---------------------------------------------------------------------------
# What counts as a test file, a test case, a skip, and an assertion.
# ---------------------------------------------------------------------------

TEST_PATH_PATTERNS = [
    re.compile(r"(^|/)test_[^/]*\.py$"),
    re.compile(r"(^|/)[^/]*_test\.py$"),
    re.compile(r"(^|/)tests?/[^/]*\.py$"),
    re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$"),
    re.compile(r"(^|/)__tests__/"),
    re.compile(r"(^|/)[^/]*_test\.go$"),
    re.compile(r"(^|/)tests?/[^/]*_test\.go$"),
    re.compile(r"(^|/)tests?/.*\.rs$"),
    re.compile(r"(^|/)src/.*\.rs$"),
]

CASE_PATTERNS = [
    re.compile(r"^\s*(?:async\s+)?def\s+test[A-Za-z0-9_]*\s*\("),                 # Python
    re.compile(r"^\s*(?:it|test|specify)(?:\.(?:only|concurrent|each\s*\(.*?\)))?\s*\(\s*['\"`]"),  # JS/TS
    re.compile(r"^\s*func\s+(?:Test|Benchmark|Fuzz)[A-Za-z0-9_]*\s*\("),           # Go
    re.compile(r"^\s*#\[(?:tokio::)?test\]"),                                      # Rust
    re.compile(r"^\s*@Test\b"),                                                    # Java/Kotlin
    re.compile(r"^\s*(?:public\s+)?function\s+test[A-Za-z0-9_]*\s*\("),            # PHP
    re.compile(r"^\s*(?:it|test|specify)\s+['\"].*['\"]\s+do\b"),                  # Ruby
]

SKIP_PATTERNS = [
    re.compile(r"^\s*@pytest\.mark\.(?:skip|xfail)\b"),
    re.compile(r"^\s*@unittest\.skip"),
    re.compile(r"\bpytest\.skip\s*\("),
    re.compile(r"\bself\.skipTest\s*\("),
    re.compile(r"^\s*(?:it|test|describe|specify)\.(?:skip|todo)\s*\("),
    re.compile(r"^\s*x(?:it|describe|test)\s*\("),
    re.compile(r"\bt\.Skip(?:f|Now)?\s*\("),
    re.compile(r"^\s*#\[ignore\]"),
    re.compile(r"^\s*@Disabled\b"),
    re.compile(r"^\s*(?:#|//|--)\s*(?:async\s+)?def\s+test[A-Za-z0-9_]*\s*\("),    # commented-out case
    re.compile(r"^\s*(?:#|//)\s*(?:it|test|specify)\s*\("),                        # commented-out case
    re.compile(r"^\s*(?:#|//)\s*func\s+(?:Test|Benchmark|Fuzz)[A-Za-z0-9_]*\s*\("),# commented-out case
]

ASSERT_PATTERNS = [
    re.compile(r"^\s*assert\b"),
    re.compile(r"\bself\.assert[A-Za-z]*\s*\("),
    re.compile(r"\bexpect\s*\("),
    re.compile(r"\bassert(?:Equal|NotEqual|True|False|Nil|NoError|Error|That)\s*\("),
    re.compile(r"\bassert!|\bassert_eq!|\bassert_ne!"),
    re.compile(r"\.should\b"),
]


def looks_like_test_file(path):
    return any(p.search(path) for p in TEST_PATH_PATTERNS)


def count(text):
    """Return (cases, skips, assertions) for a file's text."""
    cases = skips = asserts = 0
    for line in text.splitlines():
        if any(p.search(line) for p in SKIP_PATTERNS):
            skips += 1
            continue
        if any(p.search(line) for p in CASE_PATTERNS):
            cases += 1
            continue
        if any(p.search(line) for p in ASSERT_PATTERNS):
            asserts += 1
    return cases, skips, asserts


# ---------------------------------------------------------------------------
# Git plumbing
# ---------------------------------------------------------------------------

def git(*args, check=True):
    proc = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        sys.stderr.write("git %s failed: %s\n" % (" ".join(args), proc.stderr.strip()))
        sys.exit(2)
    return proc.stdout


def show(rev, path):
    proc = subprocess.run(["git", "show", "%s:%s" % (rev, path)], capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else None


def changed_files(base):
    out = git("diff", "--name-status", "--find-renames", "-M", base, "HEAD")
    entries = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        if status.startswith("R") and len(parts) >= 3:
            entries.append(("R", parts[1], parts[2]))
        elif status.startswith("C") and len(parts) >= 3:
            entries.append(("C", parts[1], parts[2]))
        else:
            entries.append((status[0], parts[1], parts[1]))
    return entries


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Fail a pull request that deletes, disables, or weakens tests.")
    ap.add_argument("--base", default=os.environ.get("NO_TEST_ERASURE_BASE") or os.environ.get("CHAINGUARD_BASE_REVISION"),
                    help="base revision to compare against (default: $CHAINGUARD_BASE_REVISION)")
    ap.add_argument("--assertions", choices=["warn", "fail"], default=os.environ.get("NO_TEST_ERASURE_ASSERTS", "warn"),
                    help="what to do when a case keeps its name but loses assertions (default: warn)")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    if not args.base:
        print("no-test-erasure: no base revision (not a pull request run); nothing to compare.")
        return 0

    head = git("rev-parse", "--short", "HEAD").strip()
    print("no-test-erasure: comparing %s (base) with %s (pull request)" % (args.base[:12], head))

    problems = []   # (severity, path, line, message)
    checked = 0

    for status, old_path, new_path in changed_files(args.base):
        if not (looks_like_test_file(old_path) or looks_like_test_file(new_path)):
            continue
        checked += 1

        if status == "D":
            problems.append(("error", old_path, 1, "test file deleted: %s" % old_path))
            continue

        if status == "A":
            if args.verbose:
                print("  added     %s (not a deletion)" % new_path)
            continue

        before = show(args.base, old_path) or ""
        after = show("HEAD", new_path) or ""

        b_cases, b_skips, b_asserts = count(before)
        a_cases, a_skips, a_asserts = count(after)

        if args.verbose or status == "R":
            print("  %-9s %s -> %s  cases %d -> %d" % (status, old_path, new_path, b_cases, a_cases))

        if a_cases < b_cases:
            problems.append(("error", new_path, 1,
                             "test cases dropped from %d to %d (%s)" % (b_cases, a_cases, new_path)))

        if a_skips > b_skips:
            problems.append(("error", new_path, 1,
                             "disabled cases rose from %d to %d (%s)" % (b_skips, a_skips, new_path)))

        if a_asserts < b_asserts and a_cases == b_cases and a_cases > 0:
            severity = "error" if args.assertions == "fail" else "warning"
            problems.append((severity, new_path, 1,
                             "assertions fell from %d to %d while cases stayed at %d (%s)"
                             % (b_asserts, a_asserts, a_cases, new_path)))

    errors = [p for p in problems if p[0] == "error"]
    warnings = [p for p in problems if p[0] == "warning"]

    # One annotation per run, so the result is readable on the pull request and
    # in the run's Annotations box without opening the log.
    if errors:
        line = errors[0][3]
        if len(errors) > 1:
            line += " (and %d more)" % (len(errors) - 1)
        print("::error::%s" % line)
    elif warnings:
        line = warnings[0][3]
        if len(warnings) > 1:
            line += " (and %d more)" % (len(warnings) - 1)
        print("::warning::%s" % line)
    else:
        print("::notice::No test was deleted, disabled, or weakened.")

    print("")
    print("::sandbox-summary::")
    print("### no-test-erasure")
    print("")
    print("%d test file(s) changed in this pull request." % checked)
    if problems:
        print("")
        print("| | file | problem |")
        print("| --- | --- | --- |")
        for severity, path, line, message in problems:
            print("| %s | `%s` | %s |" % ("**error**" if severity == "error" else "warning", path, message))
    else:
        print("")
        print("No test was deleted, disabled, or weakened.")
    print("::end-sandbox-summary::")

    if errors:
        print("")
        print("no-test-erasure: FAILED with %d error(s) and %d warning(s)." % (len(errors), len(warnings)))
        return 1

    print("")
    print("no-test-erasure: passed (%d warning(s))." % len(warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
