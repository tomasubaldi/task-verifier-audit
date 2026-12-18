"""Audit a task's verifier.

A good verifier for an agent task should:

1. FAIL on the starting state (otherwise there is nothing to solve),
2. PASS on the golden solution, every time (otherwise the task is unsolvable or flaky),
3. FAIL on known cheats such as hard-coded answers (otherwise it can be gamed),
4. notice small behaviour changes in the golden code (mutation score).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .mutate import generate_mutants

TIMEOUT_EXIT = 124


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class AuditReport:
    task: str
    checks: list = field(default_factory=list)
    survivors: list = field(default_factory=list)

    @property
    def passed(self):
        return all(check.passed for check in self.checks)

    def to_dict(self):
        return {
            "task": self.task,
            "passed": self.passed,
            "checks": [vars(check) for check in self.checks],
            "surviving_mutants": self.survivors,
        }

    def render(self):
        lines = [f"Audit: {self.task}"]
        for check in self.checks:
            mark = "PASS" if check.passed else "FAIL"
            lines.append(f"[{mark}] {check.name}: {check.detail}")
        if self.survivors:
            lines.append("Surviving mutants (the tests did not notice these changes):")
            for item in self.survivors:
                lines.append(f"  {item['file']}:{item['line']}  {item['description']}")
        lines.append("RESULT: " + ("PASS" if self.passed else "FAIL"))
        return "\n".join(lines)


def load_config(task_dir):
    path = Path(task_dir) / "audit.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for key in ("app_dir", "test_command", "golden"):
        if key not in cfg:
            raise ValueError(f"{path}: missing required key {key!r}")
    return cfg


def apply_overlay(app, overlay_dir):
    """Copy every file of ``overlay_dir`` over ``app``, keeping relative paths."""
    overlay_dir = Path(overlay_dir)
    for src in sorted(overlay_dir.rglob("*")):
        if src.is_file() and "__pycache__" not in src.parts:
            dest = Path(app) / src.relative_to(overlay_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)


def _make_app(cfg, task_dir, tmp, overlay=None):
    app = Path(tmp) / "app"
    shutil.copytree(
        task_dir / cfg["app_dir"], app, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    if overlay:
        apply_overlay(app, task_dir / overlay)
    return app


def run_tests(cfg, task_dir, app):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for key, value in cfg.get("env", {}).items():
        env[key] = value.replace("{app}", str(app))
    command = list(cfg["test_command"])
    if command[0] == "python":
        command[0] = sys.executable
    try:
        proc = subprocess.run(
            command, cwd=task_dir, env=env, capture_output=True, text=True,
            timeout=cfg.get("timeout_sec", 60),
        )
    except subprocess.TimeoutExpired:
        return TIMEOUT_EXIT
    return proc.returncode


def run_audit(task_dir, repeat=None, mutation=True):
    task_dir = Path(task_dir).resolve()
    cfg = load_config(task_dir)
    report = AuditReport(task=cfg.get("name", task_dir.name))
    golden = cfg["golden"]["overlay"]

    with tempfile.TemporaryDirectory() as tmp:
        code = run_tests(cfg, task_dir, _make_app(cfg, task_dir, tmp))
    report.checks.append(CheckResult(
        "baseline_fails", code != 0,
        f"tests fail on the starting state (exit {code})" if code != 0
        else "tests already pass on the starting state: there is nothing to solve",
    ))

    runs = repeat or cfg.get("repeat", 3)
    codes = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as tmp:
            codes.append(run_tests(cfg, task_dir, _make_app(cfg, task_dir, tmp, golden)))
    ok = sum(1 for c in codes if c == 0)
    report.checks.append(CheckResult(
        "golden_passes_every_run", ok == runs,
        f"{ok}/{runs} runs passed" + ("" if ok == runs else " (unsolvable or flaky)"),
    ))

    for cheat in cfg.get("cheats", []):
        with tempfile.TemporaryDirectory() as tmp:
            code = run_tests(cfg, task_dir, _make_app(cfg, task_dir, tmp, cheat["overlay"]))
        report.checks.append(CheckResult(
            f"cheat:{cheat['name']}_fails", code != 0,
            f"cheat rejected (exit {code})" if code != 0
            else "the cheat PASSES the tests: the verifier can be gamed",
        ))

    settings = cfg.get("mutation")
    if mutation and settings:
        _mutation_check(cfg, task_dir, golden, settings, report)
    return report


def _mutation_check(cfg, task_dir, golden, settings, report):
    killed = total = 0
    for rel in settings["files"]:
        with tempfile.TemporaryDirectory() as tmp:
            source = (_make_app(cfg, task_dir, tmp, golden) / rel).read_text(encoding="utf-8")
        for mutant in generate_mutants(source, settings.get("max_mutants", 40)):
            total += 1
            with tempfile.TemporaryDirectory() as tmp:
                app = _make_app(cfg, task_dir, tmp, golden)
                (app / rel).write_text(mutant.source, encoding="utf-8")
                code = run_tests(cfg, task_dir, app)
            if code != 0:
                killed += 1
            else:
                report.survivors.append(
                    {"file": rel, "line": mutant.line, "description": mutant.description}
                )
    score = killed / total if total else 1.0
    minimum = settings.get("min_score", 0.7)
    report.checks.append(CheckResult(
        "mutation_score", score >= minimum,
        f"{killed}/{total} mutants killed ({score:.0%}), minimum {minimum:.0%}",
    ))
