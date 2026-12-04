"""Chiavi OKX cifrate con Windows DPAPI: mai in chiaro nel file."""
import sys

import pytest

from backend.okx.private import Creds

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI solo su Windows")

from backend.okx.keys import KeyStore  # noqa: E402


def test_roundtrip(tmp_path):
    ks = KeyStore(tmp_path / "k.json")
    ks.save("real", " AK ", "SEC", "PASS")
    assert ks.load("real") == Creds("AK", "SEC", "PASS") and ks.has("real")
    # un'istanza nuova legge lo stesso file
    assert KeyStore(tmp_path / "k.json").load("real") == Creds("AK", "SEC", "PASS")


def test_file_has_no_plaintext(tmp_path):
    ks = KeyStore(tmp_path / "k.json")
    ks.save("real", "AKVALUE", "SECVALUE", "PASSVALUE")
    raw = (tmp_path / "k.json").read_text()
    assert "AKVALUE" not in raw and "SECVALUE" not in raw and "PASSVALUE" not in raw


def test_delete(tmp_path):
    ks = KeyStore(tmp_path / "k.json")
    ks.save("real", "a", "b", "c")
    ks.delete("real")
    assert not ks.has("real") and ks.load("real") is None


def test_missing_file(tmp_path):
    ks = KeyStore(tmp_path / "nope.json")
    assert not ks.has("real") and ks.load("real") is None


def test_unknown_env(tmp_path):
    with pytest.raises(ValueError):
        KeyStore(tmp_path / "k.json").save("demo", "a", "b", "c")


def test_empty_values_rejected(tmp_path):
    with pytest.raises(ValueError):
        KeyStore(tmp_path / "k.json").save("real", "", "b", "c")
    with pytest.raises(ValueError):
        KeyStore(tmp_path / "k.json").save("real", "a", "  ", "c")
