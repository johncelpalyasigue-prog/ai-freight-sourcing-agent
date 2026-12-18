"""
Static gate: no synthetic DOM .click() or JS evaluate click calls in scripts/fb_*.py.

Allowed only inside fb_human.py trusted CDP input helpers (Bézier mouse press/release).
Scans Python AST calls (obj.click(...)) and non-docstring string literals (evaluate JS `el.click()`).
Comments are ignored (not executable), docstrings are ignored.

Run: python scripts/test_fb_no_synthetic_clicks.py
Exit code 0 = clean, 1 = violations found.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
WHITELIST = {"fb_human.py"}
_JS_CLICK_RE = re.compile(r"\.click\s*\(")


def _docstring_constant_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", None)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def scan_file(path: Path) -> list[dict[str, Any]]:
    src = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(src, filename=str(path))
    doc_ids = _docstring_constant_ids(tree)
    violations: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "click":
                violations.append(
                    {"file": path.name, "line": node.lineno, "kind": "method_call", "detail": "attribute .click() call"}
                )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in doc_ids:
                continue
            if _JS_CLICK_RE.search(node.value):
                violations.append(
                    {"file": path.name, "line": node.lineno, "kind": "js_string", "detail": "string literal contains .click("}
                )
    return violations


def scan_dir(scripts_dir: Path = SCRIPTS_DIR) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for path in sorted(scripts_dir.glob("fb_*.py")):
        if path.name in WHITELIST:
            continue
        violations.extend(scan_file(path))
    return violations


def main() -> int:
    violations = scan_dir()
    if violations:
        print(f"[GATE] FAIL — {len(violations)} synthetic click violation(s):")
        for v in violations:
            print(f"  {v['file']}:{v['line']} [{v['kind']}] {v['detail']}")
        return 1
    files = sorted(p.name for p in SCRIPTS_DIR.glob("fb_*.py") if p.name not in WHITELIST)
    print(f"[GATE] PASS — 0 synthetic .click() calls/js strings across {len(files)} scripts/fb_*.py files (fb_human.py whitelisted).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
