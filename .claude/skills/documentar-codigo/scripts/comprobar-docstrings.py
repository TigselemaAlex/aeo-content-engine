"""Check that a documentation pass changed only docstrings, and that what it wrote still passes.

Run it twice from anywhere inside the repository:

    python comprobar-docstrings.py antes <file> [<file> ...]   # before editing: save a fingerprint
    python comprobar-docstrings.py despues                      # after editing: compare and check
    python comprobar-docstrings.py --probar                     # self-check

The fingerprint ignores docstrings (Python) or ``/** */`` blocks (TypeScript) and keeps
everything else, ``#`` and ``//`` comments included, so any other change shows up.
After comparing, it runs only the checks a docstring can break: Ruff (lint and format)
and the doctests of the touched Python files, and Prettier on the touched web files.
The full ``pnpm lint`` and ``pnpm test`` run once later, in the main session.

Exit code 0 when everything passes, 1 otherwise. Output without accents, like the hooks.
"""

import ast
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path

TAIL_LINES = 30  # enough of a failing tool's output to see the error without flooding context


def git(*args: str) -> str:
    """Run git and return its stdout without the trailing newline."""
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def py_fingerprint(source: str) -> str:
    """Return the module's AST without bare string statements, plus its ``#`` comments."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list):
            kept = [
                s
                for s in body
                if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str))
            ]
            node.body = kept or [ast.Pass()]
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    comments = [t.string for t in tokens if t.type == tokenize.COMMENT]
    return ast.dump(tree) + "\n#" + "\n#".join(comments)


def ts_fingerprint(source: str) -> str:
    """Return the file without ``/** */`` blocks and without any whitespace."""
    return re.sub(r"\s+", "", re.sub(r"/\*\*[\s\S]*?\*/", "", source))


def fingerprint(path: Path) -> str:
    """Fingerprint a Python or TypeScript file; other files are compared byte for byte."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        return py_fingerprint(text)
    if path.suffix in {".ts", ".tsx", ".mjs", ".js"}:
        return ts_fingerprint(text)
    return text


def run(cmd: list[str], cwd: Path) -> tuple[bool, str]:
    """Run a check and return whether it passed and the tail of its output."""
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, shell=sys.platform == "win32")
    out = (proc.stdout + proc.stderr).strip().splitlines()
    return proc.returncode == 0, "\n".join(out[-TAIL_LINES:])


def main() -> int:
    """Dispatch to ``antes``, ``despues`` or ``--probar``."""
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    root = Path(git("rev-parse", "--show-toplevel"))
    snapshot = root / git("rev-parse", "--git-path", "docstrings-snapshot.json")

    if mode == "--probar":
        a = 'def f(x):\n    """Old."""\n    return x  # keep\n'
        assert py_fingerprint(a) == py_fingerprint(a.replace("Old.", "New text.\n\n    More."))
        assert py_fingerprint(a) != py_fingerprint(a.replace("return x", "return x + 1"))
        assert py_fingerprint(a) != py_fingerprint(a.replace("# keep", "# changed"))
        t = "/** Old. */\nexport const a = 1; // keep\n"
        assert ts_fingerprint(t) == ts_fingerprint(t.replace("/** Old. */", "/**\n * New.\n */"))
        assert ts_fingerprint(t) != ts_fingerprint(t.replace("= 1", "= 2"))
        print("comprobar-docstrings: autocomprobacion en verde")
        return 0

    if mode == "antes":
        files = [str(Path(f).resolve().relative_to(root)).replace("\\", "/") for f in sys.argv[2:]]
        snapshot.write_text(json.dumps({f: fingerprint(root / f) for f in files}), encoding="utf-8")
        print(f"Huella guardada de {len(files)} archivos.")
        return 0

    if mode != "despues":
        print(__doc__)
        return 1
    if not snapshot.exists():
        print("Falta la huella: corre primero `antes` con los archivos que vas a documentar.")
        return 1

    saved: dict[str, str] = json.loads(snapshot.read_text(encoding="utf-8"))
    web = [f for f in saved if f.startswith("apps/web/") and f.endswith((".ts", ".tsx"))]
    ok = True
    report: list[str] = []

    # Prettier first: with Git on Windows the files are CRLF and Edit leaves mixed line endings.
    if web:
        passed, out = run(["pnpm", "exec", "prettier", "--write", *[f[len("apps/web/") :] for f in web]], root / "apps/web")
        report.append("- Prettier (--write): " + ("ok" if passed else "FALLA\n" + out))
        ok &= passed

    for f, before in saved.items():
        if fingerprint(root / f) != before:
            ok = False
            report.append(f"- {f}: CAMBIO FUERA DE LOS DOCSTRINGS. Mira `git diff -- {f}` y deshazlo con Edit.")
    if all("FUERA" not in r for r in report):
        report.append(f"- Solo docstrings: ok en los {len(saved)} archivos.")

    py = [f[len("worker/") :] for f in saved if f.startswith("worker/") and f.endswith(".py")]
    if py:
        worker = root / "worker"
        for name, cmd in [
            ("Ruff", ["uv", "run", "ruff", "check", *py]),
            ("Ruff format", ["uv", "run", "ruff", "format", "--check", *py]),
        ]:
            passed, out = run(cmd, worker)
            report.append(f"- {name}: " + ("ok" if passed else "FALLA\n" + out))
            ok &= passed
        src = [f for f in py if f.startswith("src/")]
        if src:
            # pyproject adds --doctest-modules, so naming the files runs only their doctests.
            passed, out = run(["uv", "run", "python", "-m", "pytest", "-q", *src], worker)
            no_tests = "no tests ran" in out
            report.append("- Doctests: " + ("ok" if passed or no_tests else "FALLA\n" + out) + (" (no hay)" if no_tests else ""))
            ok &= passed or no_tests

    print("\n".join(report))
    if ok:
        snapshot.unlink()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
