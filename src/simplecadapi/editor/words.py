"""What the editor says to a person, kept translatable.

A sentence the page shows is sent as ``{"text": <English, with {{name}} slots>, "vars": {...}}`` next to the plain English
(``"error"``, ``"info"``, ...). The page looks the text up in its locale table, keyed by the English, and fills the slots;
the library itself stays English, and readers that only know the plain field (the CLI, an agent, an older page) still get
the whole sentence.
"""

from __future__ import annotations

from typing import Any

Words = dict[str, Any]


def words(text: str, **values: Any) -> Words:
    return {"text": text, "vars": {key: str(value) for key, value in values.items()}}


def spoken(said: Words) -> str:
    """The English sentence of *said*, its slots filled (for logs, the CLI and other readers)."""
    text = str(said.get("text", ""))
    for key, value in (said.get("vars") or {}).items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def said_status(kind: str, text: str, **values: Any) -> dict[str, Any]:
    """A ``status`` message for the page (*kind*: ``error``, ``info`` or ``working``), plain and translatable."""
    said = words(text, **values)
    return {"type": "status", kind: spoken(said), "said": said}


def refusal(text: str, **values: Any) -> dict[str, Any]:
    """The body of a refused request: ``{"ok": false, "error": <English>, "said": <words>}``."""
    said = words(text, **values)
    return {"ok": False, "error": spoken(said), "said": said}


__all__ = ["Words", "refusal", "said_status", "spoken", "words"]
