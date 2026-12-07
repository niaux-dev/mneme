"""JSON Schemas of the Mneme documents (record, plot description, JSON item file)."""

from __future__ import annotations

import json
from importlib import resources

NAMES = ("record", "plot", "file")


def schema(name: str) -> dict:
    if name not in NAMES:
        raise KeyError(f"no schema {name!r}; have {NAMES}")
    return json.loads(resources.files(__name__).joinpath(f"{name}-1.json").read_text())
