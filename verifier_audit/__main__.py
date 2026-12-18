"""Command line: python -m verifier_audit <task_dir>."""
import argparse
import json
import sys
from pathlib import Path

from .audit import run_audit


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="verifier_audit",
        description="Audit the verifier of an agent task (baseline, golden, cheats, mutation).",
    )
    parser.add_argument("task_dir", help="folder that contains audit.json")
    parser.add_argument("--repeat", type=int, help="golden runs used to detect flakiness")
    parser.add_argument("--no-mutation", action="store_true", help="skip the mutation check")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    try:
        report = run_audit(Path(args.task_dir), repeat=args.repeat, mutation=not args.no_mutation)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report.to_dict(), indent=2) if args.json else report.render())
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
