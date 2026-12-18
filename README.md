# task-verifier-audit

A small Python CLI that audits the **verifier** of an agent / RL task. Writing a task is the
easy part; knowing that its grader is fair and hard to game is the hard part. This tool
automates the first checks I would do by hand.

> **Honest scope.** A learning project, drafted with AI assistance (Claude) and reviewed by me.
> It is a minimal tool (standard library only), not a replacement for a real harness, and it
> has only been tried on the two tiny examples in `examples/`.

## What it checks

| Check | Question it answers | Fails when |
| --- | --- | --- |
| `baseline_fails` | Is there something to solve? | The tests already pass on the starting state |
| `golden_passes_every_run` | Is the task solvable and stable? | The golden solution fails, or fails in some of N runs (flaky) |
| `cheat:<name>_fails` | Can the grader be gamed? | A known cheat (hard-coded answers, etc.) passes the tests |
| `mutation_score` | Do the tests notice behaviour changes? | Too few single-change mutants of the golden code are caught |

The mutation engine uses the `ast` module: it flips comparisons and operators, negates
conditions, changes constants and strings, and replaces return values. Surviving mutants
are listed with file and line, which tells you what the tests do not check. Some survivors
can be equivalent mutants (same behaviour), so read them as hints, not as proof.

## Usage

```bash
python -m verifier_audit examples/slugify_strong
python -m verifier_audit examples/slugify_weak
python -m verifier_audit path/to/task --repeat 5 --no-mutation --json
```

Exit code: `0` all checks pass, `1` some check failed, `2` bad configuration.

### Task folder

```
audit.json        configuration (see below)
app/              starting state the agent would receive
solution/         golden solution, copied over app/ keeping relative paths
cheats/<name>/    optional cheat overlays that must NOT pass
tests/            the verifier
```

```json
{
  "name": "slugify (strong tests)",
  "app_dir": "app",
  "test_command": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
  "env": {"PYTHONPATH": "{app}"},
  "golden": {"overlay": "solution"},
  "cheats": [{"name": "hardcode_known_cases", "overlay": "cheats/hardcode"}],
  "mutation": {"files": ["textutil/slug.py"], "max_mutants": 40, "min_score": 0.7},
  "repeat": 3
}
```

`{app}` is replaced by the temporary copy of the app, so the real files are never touched.

## Example: a weak verifier gets caught

`examples/slugify_weak` has two tests that the golden solution passes and the buggy start
fails, so it *looks* fine. But a cheat that memorises those two inputs also passes:

```
$ python -m verifier_audit examples/slugify_weak
Audit: slugify (weak tests)
[PASS] baseline_fails: tests fail on the starting state (exit 1)
[PASS] golden_passes_every_run: 3/3 runs passed
[FAIL] cheat:hardcode_known_cases_fails: the cheat PASSES the tests: the verifier can be gamed
[PASS] mutation_score: 8/8 mutants killed (100%), minimum 70%
RESULT: FAIL
```

`examples/slugify_strong` has eleven varied cases and passes every check. Note that the weak
suite still scores 100% on mutation: mutation score alone would not have caught it, and the
cheat check did. That is why the tool runs both.

## Tests

```bash
pip install pytest
python -m pytest
```

## Known limits

- Cheats are written by hand; the tool does not invent them.
- Mutation testing is slow for large projects (one test run per mutant) and the operator set is small.
- Tests run in a temporary directory, not in a container, so it does not isolate the sandbox.
