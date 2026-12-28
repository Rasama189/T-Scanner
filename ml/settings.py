"""Impostazioni e cartelle del modulo ML (separate da quelle dello scanner)."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "ml" / "config.yaml"
DATA = ROOT / "data" / "ml"


def load(path: Path | None = None) -> dict:
    return yaml.safe_load((path or CONFIG).read_text(encoding="utf-8"))
