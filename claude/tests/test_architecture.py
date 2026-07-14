"""The layering rule as an executable assertion: the domain layer must not
know that SQLite or the CLI framework exist. Runs in a subprocess so modules
imported by the test harness itself cannot mask a violation."""
import subprocess
import sys

PROGRAM = """
import importlib, pkgutil, sys
import agent_ledger.domain as domain

for module in pkgutil.iter_modules(domain.__path__):
    importlib.import_module(f"agent_ledger.domain.{module.name}")

leaked = {"sqlite3", "argparse"} & set(sys.modules)
assert not leaked, f"domain layer pulled in: {leaked}"
"""


def test_domain_imports_neither_sqlite3_nor_argparse():
    result = subprocess.run(
        [sys.executable, "-c", PROGRAM], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
