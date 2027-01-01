# no-test-erasure

A [Chainguard Check](https://www.chainguard.dev/docs/chainguard/checks) that fails a pull request which deletes, disables, or weakens tests.

An agent that is asked to make a red build green will delete the failing test. That is the cheapest way to a green build, and it is how a test suite quietly stops testing anything. This check reads the pull request against its base commit and blocks that move.

## When it fails

| Rule | Fails when |
| --- | --- |
| Deleted test file | a file the check recognises as a test file is deleted |
| Dropped cases | a test file keeps fewer test cases than it had on the base branch |
| Disabled cases | a test file gains `skip`, `xfail`, `#[ignore]`, `@Disabled`, `xit`, `.todo`, or a commented-out case |
| Weakened cases | a test file keeps its cases but loses assertions (a warning by default; `--assertions=fail` makes it block) |

It passes when a test is added, when a case is renamed with the case kept, when a test moves to another file with the total preserved, or when a pull request touches no test file.

## How it counts

The check reads both versions of every changed test file, the base commit's and the pull request's own commit, and counts:

- **cases**: `def test_*` (Python), `it(...)` / `test(...)` / `specify(...)` (JavaScript and TypeScript), `func Test*` (Go), `#[test]` (Rust), `@Test` (Java and Kotlin), `function test*` (PHP), `it "..." do` (Ruby);
- **disabled cases**: the skip markers listed above, plus cases commented out;
- **assertions**: `assert`, `self.assert*`, `expect(...)`, Go and Rust assert macros, `assertThat`, `.should`.

Nothing is guessed. Every number the check prints comes from reading those two versions of the file.

## What it does not do

- It does not run your tests, so it does not know whether they pass. It is a check on what the pull request changed, not a replacement for your test run.
- It does not judge whether a test is *good*, only whether it survived.
- The counting is a set of language patterns, so a project that generates tests, or writes them in a style the patterns do not list, can pass while losing coverage. Add the pattern to `scripts/no_test_erasure.py` before you rely on it there.

## Use it in your repository

1. Copy `.chainguard/ci.yaml` and `scripts/no_test_erasure.py` into your repository.
2. Change `packages` in `.chainguard/ci.yaml` to the interpreters your repository already uses; `git` is required, because the check compares two commits.
3. Push the branch and open a pull request. Chainguard Checks runs the check on every pull request from then on.

Run it locally, without Chainguard, against any base revision:

```shell
NO_TEST_ERASURE_BASE=origin/main python3 scripts/no_test_erasure.py --verbose
```

Options:

```shell
python3 scripts/no_test_erasure.py --base <rev> --assertions warn|fail --verbose
```

## Demonstration

This repository is its own demonstration: `sample/test_calc.py` holds six cases, and one of them is deleted on purpose so the check has something to catch.

In this demo the check runs on GitHub Actions, because Chainguard Checks is not enabled for this organization yet. The Check itself is written for Chainguard Checks in `.chainguard/ci.yaml` and passes `chainctl checks validate .`; moving it to Chainguard Checks is a matter of enabling Checks and opening a pull request.

The evidence is in the pull requests:

- [#4](https://github.com/biyoun98-lab/no-test-erasure/pull/4) is the whole save in one pull request: the first commit deletes `test_divide_by_zero`, and the check fails with `test cases dropped from 6 to 5 (sample/test_calc.py)`; the second commit restores the case, and the check passes with `No test was deleted, disabled, or weakened.` The deletion is deliberate: this is a demo of an agent that "fixes" a red build by removing the test that fails, and of the check that stops it.
- [A](https://github.com/biyoun98-lab/no-test-erasure/pull/1) deletes a case and is failed by the check; [B](https://github.com/biyoun98-lab/no-test-erasure/pull/3) restores it and passes.

## Licence

MIT. See [LICENSE](LICENSE).
