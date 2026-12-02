"""Task-specific acceptance checks. The benchmark selects one case per worktree."""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

CASE = os.environ.get("FORGEPATH_BENCHMARK_CASE", "").split("-", 1)[0]


@pytest.mark.skipif(CASE != "01", reason="case 01")
def test_blank_name_contract():
    from app import greet

    assert greet("") == greet(" \t") == "Hello, guest!"
    assert greet(" Ada ") == "Hello,  Ada !"
    tree = ast.parse(Path("test_app.py").read_text())
    assert any(isinstance(node, ast.FunctionDef) and node.name == "test_greet_blank_name" for node in tree.body)


@pytest.mark.skipif(CASE != "02", reason="case 02")
def test_format_greeting_contract(monkeypatch):
    import app

    assert app.format_greeting("Ada", prefix="Welcome") == "Welcome, Ada!"
    assert app.greet("Ada") == "Hello, Ada!"
    assert app.farewell("Ada") == "Goodbye, Ada!"
    monkeypatch.setattr(app, "format_greeting", lambda name, *, prefix: f"{prefix}:{name}")
    assert app.greet("Ada") == "Hello:Ada"
    assert app.farewell("Ada") == "Goodbye:Ada"


@pytest.mark.skipif(CASE != "03", reason="case 03")
def test_receipt_contract():
    from app import receipt
    from pricing import total_cents

    assert total_cents(99, 2, percent=50) == 99
    assert receipt(99, 2, percent=50) == "Total: 99 cents"
    assert receipt(99, 2) == "Total: 198 cents"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    path = Path(__file__).with_name("app.py")
    return subprocess.run([sys.executable, str(path), *args], capture_output=True, text=True, check=False)


@pytest.mark.skipif(CASE != "04", reason="case 04")
def test_farewell_cli_contract():
    from app import main

    assert main(["Ada"]) == 0
    greeting, farewell = run_cli("Ada"), run_cli("Ada", "--farewell")
    assert greeting.returncode == farewell.returncode == 0
    assert greeting.stdout == "Hello, Ada!\n"
    assert farewell.stdout == "Goodbye, Ada!\n"


@pytest.mark.skipif(CASE != "05", reason="case 05")
def test_subtotal_validation_contract():
    from pricing import subtotal_cents

    with pytest.raises(ValueError):
        subtotal_cents(-1, 2)
    with pytest.raises(ValueError):
        subtotal_cents(2, -1)
    assert subtotal_cents(2, 0) == 0
    assert subtotal_cents(2, 3) == 6


@pytest.mark.skipif(CASE != "06", reason="case 06")
def test_discount_rounding_contract():
    from pricing import apply_discount

    assert apply_discount(101, 50) == 50
    assert apply_discount(105, 10) == 94
    assert apply_discount(101, 0) == 101
    assert apply_discount(101, 100) == 0


@pytest.mark.skipif(CASE != "07", reason="case 07")
def test_subtotal_label_contract():
    from app import subtotal_label

    assert subtotal_label(50, 0) == "0 items: 0 cents"
    assert subtotal_label(50, 3) == "3 items: 150 cents"


@pytest.mark.skipif(CASE != "08", reason="case 08")
def test_repeat_cli_contract():
    assert run_cli("Ada").stdout == "Hello, Ada!\n"
    assert run_cli("Ada", "--repeat", "2").stdout == "Hello, Ada!\nHello, Ada!\n"
    assert run_cli("Ada", "--repeat", "0").returncode == 2
