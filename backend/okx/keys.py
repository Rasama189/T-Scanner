"""Chiavi API OKX salvate in data/okx_keys.json, cifrate con Windows DPAPI (legate all'utente Windows).

Il file non contiene mai le chiavi in chiaro; vengono decifrate solo in memoria dal programma.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
from pathlib import Path

from backend.config import DATA_DIR
from backend.okx.private import Creds

ENVS = ("real",)
_ENTROPY = b"scanner-okx-keys-v1"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    b = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    b._buf = buf  # tiene vivo il buffer
    return b


def _take(out: _Blob) -> bytes:
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    src, ent, out = _blob(data), _blob(_ENTROPY), _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1,
                                                  ctypes.byref(out)):
        raise OSError("Cifratura delle chiavi non riuscita")
    return _take(out)


def unprotect(blob: bytes) -> bytes:
    src, ent, out = _blob(blob), _blob(_ENTROPY), _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1,
                                                    ctypes.byref(out)):
        raise OSError("Decifratura delle chiavi non riuscita")
    return _take(out)


class KeyStore:
    def __init__(self, path: Path = DATA_DIR / "okx_keys.json"):
        self.path = path

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, d: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _check(env: str) -> None:
        if env not in ENVS:
            raise ValueError("Conto sconosciuto")

    def save(self, env: str, key: str, secret: str, passphrase: str) -> None:
        self._check(env)
        vals = [(v or "").strip() for v in (key, secret, passphrase)]
        if not all(vals):
            raise ValueError("Servono chiave, segreto e passphrase")
        blob = protect(json.dumps(vals).encode())
        d = self._read()
        d[env] = base64.b64encode(blob).decode()
        self._write(d)

    def load(self, env: str) -> Creds | None:
        self._check(env)
        raw = self._read().get(env)
        if not raw:
            return None
        try:
            k, s, p = json.loads(unprotect(base64.b64decode(raw)))
        except (OSError, ValueError):
            return None
        return Creds(k, s, p)

    def has(self, env: str) -> bool:
        self._check(env)
        return bool(self._read().get(env))

    def delete(self, env: str) -> None:
        self._check(env)
        d = self._read()
        if d.pop(env, None) is not None:
            self._write(d)


keystore = KeyStore()
