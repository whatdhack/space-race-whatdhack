#!/usr/bin/env python3
"""Lint + local runtime for Space Race flight-VM programs (SKILL.md section 6.1).

    python3 tools/vm_runtime.py flight_sw/ascent_v1.py     # lint only

The real VM is a deterministic Python subset. This linter rejects the constructs the docs
list as compile errors, so `400 compile_error` surprises are caught for free. The local
runtime executes the script with CPython plus the VM builtins; it approximates the op
budget by counting executed lines (the server counts finer-grained ops, so keep a margin).
"""
from __future__ import annotations

import ast
import math
import sys

MAX_SOURCE_BYTES = 24_576
OPS_PER_STEP = 4_000

ALLOWED_AUG = (ast.Add, ast.Sub, ast.Mult, ast.Div)
FORBIDDEN = {
    ast.Lambda: "lambda", ast.ClassDef: "class", ast.Try: "try/except", ast.With: "with",
    ast.Global: "global", ast.Nonlocal: "nonlocal", ast.Delete: "del", ast.Assert: "assert",
    ast.Yield: "yield", ast.YieldFrom: "yield from", ast.AsyncFunctionDef: "async def",
    ast.Await: "await", ast.ListComp: "list comprehension", ast.DictComp: "dict comprehension",
    ast.SetComp: "set comprehension", ast.GeneratorExp: "generator expression",
    ast.JoinedStr: "f-string", ast.Raise: "raise", ast.Starred: "*args", ast.Set: "set literal",
}
if hasattr(ast, "TryStar"):
    FORBIDDEN[ast.TryStar] = "try/except*"
if hasattr(ast, "Match"):
    FORBIDDEN[ast.Match] = "match"

BUILTINS = {
    "abs": abs, "fabs": math.fabs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "hypot": math.hypot,
    "exp": math.exp, "log": math.log, "log10": math.log10, "pow": pow, "floor": math.floor, "ceil": math.ceil,
    "round": round, "radians": math.radians, "degrees": math.degrees,
    "clamp": lambda x, lo, hi: lo if x < lo else (hi if x > hi else x),
    "min": min, "max": max, "sum": sum, "len": len, "int": int, "float": float, "bool": bool,
    "isnan": math.isnan, "isinf": math.isinf, "range": range, "True": True, "False": False, "None": None,
}
ALLOWED_METHODS = {"get"}  # d.get(k, default); list.append is not documented, so it's flagged as a warning


def lint(source: str, entry: str = "step") -> tuple[list, list]:
    errors, warnings = [], []
    if len(source.encode()) > MAX_SOURCE_BYTES:
        errors.append(f"source is {len(source.encode())} bytes > {MAX_SOURCE_BYTES}")
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [f"line {e.lineno}: syntax error: {e.msg}"], []
    has_entry = False
    for node in ast.walk(tree):
        ln = getattr(node, "lineno", "?")
        for kind, name in FORBIDDEN.items():
            if isinstance(node, kind):
                errors.append(f"line {ln}: `{name}` is not supported by the VM")
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
            errors.append(f"line {ln}: `is`/`is not` not supported (use == None / != None)")
        if isinstance(node, ast.AugAssign) and not isinstance(node.op, ALLOWED_AUG):
            errors.append(f"line {ln}: augmented operator {type(node.op).__name__} not supported (only += -= *= /=)")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names]
            if isinstance(node, ast.ImportFrom) or names != ["math"]:
                errors.append(f"line {ln}: only `import math` is allowed")
        if isinstance(node, ast.Attribute):
            base = node.value.id if isinstance(node.value, ast.Name) else None
            if base == "math":
                if node.attr not in ("pi", "e", "tau") and node.attr not in BUILTINS:
                    warnings.append(f"line {ln}: math.{node.attr} may not exist in the VM (documented: math.pi/e/tau)")
            elif node.attr not in ALLOWED_METHODS:
                warnings.append(f"line {ln}: method/attribute `.{node.attr}` is not documented for the VM")
        if isinstance(node, ast.FunctionDef) and node.name == entry:
            has_entry = True
            if len(node.args.args) != 2:
                errors.append(f"line {ln}: `{entry}` must take exactly (telem, mem)")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id not in BUILTINS and not _defined(tree, node.func.id):
                errors.append(f"line {ln}: `{node.func.id}()` is not a VM builtin")
    if not has_entry:
        errors.append(f"missing `def {entry}(telem, mem):`")
    return errors, warnings


def _defined(tree, name) -> bool:
    return any(isinstance(n, ast.FunctionDef) and n.name == name for n in ast.walk(tree))


class OpBudgetExceeded(RuntimeError):
    pass


def load_step_function(path: str, entry: str = "step", check_budget: bool = True):
    with open(path) as f:
        source = f.read()
    errors, warnings = lint(source, entry)
    if errors:
        raise SystemExit("compile_error (lint):\n  " + "\n  ".join(errors))
    for w in warnings:
        print(f"lint warning: {w}", file=sys.stderr)
    env = dict(BUILTINS)
    env["math"] = math
    def _import(name, *a, **k):
        if name != "math":
            raise ImportError(f"only `import math` is allowed (got {name})")
        return math
    env["__builtins__"] = {"__import__": _import}
    exec(compile(source, path, "exec"), env)
    fn = env[entry]
    if not check_budget:
        return fn

    def wrapped(telem, mem):
        count = [0]

        def tracer(frame, event, arg):
            if frame.f_code.co_filename != path:
                return None
            if event == "line":
                count[0] += 1
                if count[0] * 4 > OPS_PER_STEP:  # ~4 ops per line, rough
                    raise OpBudgetExceeded(f"~{count[0]} lines executed in one step (budget {OPS_PER_STEP} ops)")
            return tracer

        old = sys.gettrace()
        sys.settrace(tracer)
        try:
            return fn(telem, mem)
        finally:
            sys.settrace(old)

    return wrapped


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: vm_runtime.py PROGRAM.py [entry=step]")
    src = open(sys.argv[1]).read()
    errs, warns = lint(src, sys.argv[2] if len(sys.argv) > 2 else "step")
    for w in warns:
        print("warning:", w)
    for e in errs:
        print("ERROR:", e)
    print(f"{'FAIL' if errs else 'OK'}: {sys.argv[1]} ({len(src.encode())} bytes)")
    sys.exit(1 if errs else 0)
