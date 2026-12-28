"""Il modulo ML non deve poter toccare lo scanner né inviare ordini reali."""
import ast
from pathlib import Path

VIETATI = ("backend.config", "backend.storage", "backend.live", "backend.okx.private", "backend.okx.keys")
ML = Path(__file__).resolve().parent.parent


def importati(src: str):
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import):
            yield from (a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            yield n.module
            yield from (f"{n.module}.{a.name}" for a in n.names)


def vietato(m: str) -> bool:
    return any(m == v or m.startswith(v + ".") for v in VIETATI)


def test_il_controllo_riconosce_un_import_vietato():
    assert any(map(vietato, importati("from backend.okx import private")))
    assert any(map(vietato, importati("import backend.live.okx_account")))


def test_nessun_import_vietato():
    trovati = [(f.name, m) for f in ML.rglob("*.py") for m in importati(f.read_text(encoding="utf-8")) if vietato(m)]
    assert trovati == []
