"""Every worker module that docs/06 §5.1 lists by folder must be named there.

docs/06 rules over the folder tree (CLAUDE.md), so a new module of a piece type's domain
or of an adapter has to appear in its §5.1 tree. Added on 1 dec 2026: `sound.py`,
`hook_ass.py` and `sound_levels.py` (T2.7) reached the code without reaching the tree.
"""

import re
from pathlib import Path

WORKER = Path(__file__).resolve().parents[2]
DOC = WORKER.parent / "docs" / "06-arquitectura-del-codigo.md"
FOLDERS = ["src/content_engine/piece_types/*/domain", "src/content_engine/adapters/*"]


def folder_tree() -> str:
    """The text of docs/06 §5.1, the worker's folder tree."""
    text = DOC.read_text(encoding="utf8")
    found = re.search(r"### 5\.1 .*?(?=\n### 5\.2 )", text, flags=re.DOTALL)
    assert found is not None, "docs/06 has no §5.1 followed by §5.2"
    return found.group(0)


def test_every_domain_and_adapter_module_is_in_the_folder_tree() -> None:
    tree = folder_tree()
    modules = sorted(
        path.relative_to(WORKER).as_posix()
        for pattern in FOLDERS
        for folder in WORKER.glob(pattern)
        for path in folder.glob("*.py")
        if path.stem != "__init__"
    )
    missing = [module for module in modules if not re.search(rf"\b{Path(module).stem}\b", tree)]

    assert modules, "no modules found: check FOLDERS"
    assert missing == [], f"add these modules to docs/06 §5.1: {missing}"
