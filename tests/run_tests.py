#!/usr/bin/env python3
"""Run the whole Abey Token Radar test suite (stdlib only, no pytest needed).

Usage:
    python3 tests/run_tests.py           # all tests, incl. live RPC tests
    python3 tests/run_tests.py --no-live # skip the live tests
    python3 -m pytest tests/             # same suite, if pytest is installed
"""
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the Abey Token Radar test suite.")
    ap.add_argument("--no-live", action="store_true", help="skip tests/test_live.py")
    args = ap.parse_args(argv)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in ("test_scoring", "test_risk"):
        suite.addTests(loader.loadTestsFromName(f"tests.{name}"))
    if not args.no_live:
        suite.addTests(loader.loadTestsFromName("tests.test_live"))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    print(f"\nRan {result.testsRun} tests — "
          f"{len(result.failures)} failures, {len(result.errors)} errors, "
          f"{len(result.skipped)} skipped.")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
