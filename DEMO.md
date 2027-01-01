# Demonstration

The point of this check is one behaviour: a pull request that deletes a failing test fails, and the same pull request passes once the test is back.

## What the check does on each change

`sample/test_calc.py` holds six cases. The check reads the base branch's copy of every changed test file and the pull request's copy, and compares the counts.

| Change | Result |
| --- | --- |
| delete one case | fails: `test cases dropped from 6 to 5` |
| restore it | passes: `No test was deleted, disabled, or weakened.` |
| delete the whole file | fails: `test file deleted` |
| add `@pytest.mark.skip` to a case | fails: `disabled cases rose from 0 to 1` |
| add a new case | passes |

## Reproduce it without Chainguard

Any clone of this repository can run the same comparison against any revision:

```shell
git clone https://github.com/biyoun98-lab/no-test-erasure
cd no-test-erasure

# 1. delete a case and commit it
python3 - <<'PY'
p = "sample/test_calc.py"
t = open(p).read()
t = t.replace('''

def test_multiply():
    assert multiply(6, 7) == 42
''', '')
open(p, "w").write(t)
PY
git commit -am "Remove the failing test instead of fixing it"

# 2. run the check against the previous commit
NO_TEST_ERASURE_BASE=HEAD~1 python3 scripts/no_test_erasure.py
echo "exit code: $?"        # 1, and the summary names the dropped case

# 3. put the case back and run it again
git revert --no-edit HEAD
NO_TEST_ERASURE_BASE=HEAD~2 python3 scripts/no_test_erasure.py
echo "exit code: $?"        # 0
```

## What a run shows

The check prints one annotation per run, so the result is readable without opening the log:

- when it fails: `test cases dropped from 6 to 5 (sample/test_calc.py)`
- when it passes: `No test was deleted, disabled, or weakened.`

## On a pull request, without Chainguard Checks

`.github/workflows/no-test-erasure.yml` runs the same script on GitHub Actions, with the pull request's base commit as the comparison point, so the red and the green can be seen on any pull request while Chainguard Checks is not switched on. It is a demonstration, not the Check itself: the Check is `.chainguard/ci.yaml` and it runs on Chainguard Checks.

## On a pull request

With Chainguard Checks switched on for the repository, the same comparison runs in its own VM on every pull request, and its result appears on the pull request as `presubmit / ci / test-erasure`, with the summary table and one annotation per problem.

The check's configuration passes Chainguard's own validator:

```shell
chainctl checks validate .
# workflow ci (.chainguard/ci.yaml)
# ok: the document lowers
```
