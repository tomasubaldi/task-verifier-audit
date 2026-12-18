import ast
import json
import subprocess
import sys
import textwrap
from pathlib import Path

from verifier_audit import run_audit
from verifier_audit.mutate import generate_mutants

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def check(report, name):
    return next(c for c in report.checks if c.name == name)


def test_strong_example_passes_every_check():
    report = run_audit(EXAMPLES / "slugify_strong")
    assert report.passed, report.render()
    assert {c.name for c in report.checks} == {
        "baseline_fails",
        "golden_passes_every_run",
        "cheat:hardcode_known_cases_fails",
        "mutation_score",
    }


def test_weak_tests_are_flagged_because_a_hardcoded_cheat_passes():
    report = run_audit(EXAMPLES / "slugify_weak", mutation=False)
    assert not report.passed
    assert not check(report, "cheat:hardcode_known_cases_fails").passed
    assert check(report, "baseline_fails").passed
    assert check(report, "golden_passes_every_run").passed


def make_task(tmp_path, tests_body, app_body="def f():\n    return 0\n"):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "m.py").write_text(app_body)
    (tmp_path / "solution").mkdir()
    (tmp_path / "solution" / "m.py").write_text("def f():\n    return 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text(tests_body)
    (tmp_path / "audit.json").write_text(json.dumps({
        "app_dir": "app",
        "test_command": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
        "env": {"PYTHONPATH": "{app}"},
        "golden": {"overlay": "solution"},
        "repeat": 2,
    }))
    return tmp_path


def test_task_that_is_already_solved_is_reported(tmp_path):
    task = make_task(tmp_path, "from m import f\n\ndef test_f():\n    assert f() in (0, 1)\n")
    report = run_audit(task)
    assert not check(report, "baseline_fails").passed


def test_unsolvable_task_is_reported(tmp_path):
    task = make_task(tmp_path, "from m import f\n\ndef test_f():\n    assert f() == 2\n")
    report = run_audit(task)
    assert check(report, "baseline_fails").passed
    assert not check(report, "golden_passes_every_run").passed


def test_flaky_golden_is_reported(tmp_path):
    flaky = textwrap.dedent(
        """
        import pathlib
        from m import f

        def test_f():
            counter = pathlib.Path(__file__).with_name("count.txt")
            n = int(counter.read_text()) if counter.exists() else 0
            counter.write_text(str(n + 1))
            assert f() == 1 and n % 2 == 1
        """
    )
    task = make_task(tmp_path, flaky)
    report = run_audit(task, repeat=2)
    assert not check(report, "golden_passes_every_run").passed


def test_mutants_are_valid_distinct_and_deterministic():
    source = textwrap.dedent(
        '''
        def clamp(x, low, high):
            """Docstrings are never mutated."""
            if x < low and low != 0:
                return low + 1
            return high if x > high else x
        '''
    )
    first = list(generate_mutants(source))
    second = list(generate_mutants(source))
    assert [m.source for m in first] == [m.source for m in second]
    assert len(first) >= 6
    original = ast.unparse(ast.parse(source))
    for mutant in first:
        compile(mutant.source, "<mutant>", "exec")
        assert mutant.source != original
        assert "Docstrings are never mutated." in mutant.source
    descriptions = " | ".join(m.description for m in first)
    assert "comparison < -> >=" in descriptions
    assert "boolean and -> or" in descriptions
    assert "negate condition" in descriptions
    assert "return None" in descriptions


def test_max_mutants_limits_the_sample():
    source = "\n".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(20))
    assert len(list(generate_mutants(source, max_mutants=5))) <= 5


def test_cli_exit_codes_and_json_output():
    ok = subprocess.run(
        [sys.executable, "-m", "verifier_audit", str(EXAMPLES / "slugify_strong"),
         "--no-mutation", "--json"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert ok.returncode == 0
    assert json.loads(ok.stdout)["passed"] is True

    bad = subprocess.run(
        [sys.executable, "-m", "verifier_audit", str(EXAMPLES / "slugify_weak"), "--no-mutation"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert bad.returncode == 1
    assert "RESULT: FAIL" in bad.stdout

    missing = subprocess.run(
        [sys.executable, "-m", "verifier_audit", str(ROOT / "does-not-exist")],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert missing.returncode == 2
    assert missing.stderr.startswith("error:")
