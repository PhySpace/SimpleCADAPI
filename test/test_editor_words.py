"""What the editor says to a person: English with ``{{name}}`` slots, sent as ``said`` for the page to translate."""

from __future__ import annotations

from simplecadapi.editor.gui_features import GuiError
from simplecadapi.editor.words import refusal, said_status, spoken, words


def test_words_keep_the_slots_apart_and_spoken_fills_them() -> None:
    said = words("{{file}} changed: {{count}} step(s) updated", file="a.py", count=2)
    assert said == {"text": "{{file}} changed: {{count}} step(s) updated", "vars": {"file": "a.py", "count": "2"}}
    assert spoken(said) == "a.py changed: 2 step(s) updated"


def test_a_status_message_and_a_refusal_carry_the_plain_english_and_the_words() -> None:
    status = said_status("error", "could not delete: {{reason}}", reason="disk full")
    assert status == {"type": "status", "error": "could not delete: disk full", "said": {"text": "could not delete: {{reason}}", "vars": {"reason": "disk full"}}}
    refused = refusal("there is no model to export yet")
    assert refused == {"ok": False, "error": "there is no model to export yet", "said": {"text": "there is no model to export yet", "vars": {}}}


def test_a_gui_error_reads_as_its_sentence_and_keeps_its_words() -> None:
    error = GuiError("{{users}} still use {{step}}; remove those first", users="b, c", step="a")
    assert str(error) == "b, c still use a; remove those first"
    assert error.said == {"text": "{{users}} still use {{step}}; remove those first", "vars": {"users": "b, c", "step": "a"}}
    plain = GuiError("nothing to undo", conflict=True)
    assert str(plain) == "nothing to undo" and plain.conflict and plain.said["vars"] == {}
