"""Handles (task 7.6): the model sees `ref-N` for ids, and its arguments are mapped back."""

from datetime import date

import pytest
from pydantic import BaseModel

from raindeer.agents.handles import Handles, UnknownHandleError
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.security.pii import redact_identifiers


class Row(BaseModel):
    ref: ObjectRef
    others: list[ObjectRef]
    on: date


def test_each_id_gets_one_handle_in_the_order_seen() -> None:
    handles = Handles()
    first, second = new_id(), new_id()
    assert [handles.handle(first), handles.handle(second), handles.handle(first)] == [
        "ref-1",
        "ref-2",
        "ref-1",
    ]
    assert handles.resolve("ref-2") == second
    assert handles.resolve("ref-3") is None


def test_jsonable_replaces_every_id() -> None:
    handles = Handles()
    a, b = new_id(), new_id()
    row = Row(
        ref=ObjectRef(type=ObjectType.DECISION, id=a),
        others=[ObjectRef(type=ObjectType.FACT, id=b)],
        on=date(2026, 10, 4),
    )

    data = handles.jsonable({"row": row, "ids": (a, b)})

    assert data == {
        "row": {
            "ref": {"type": "decision", "id": "ref-1"},
            "others": [{"type": "fact", "id": "ref-2"}],
            "on": "2026-10-04",
        },
        "ids": ["ref-1", "ref-2"],
    }


def test_arguments_are_mapped_back_to_ids() -> None:
    handles = Handles()
    a = new_id()
    handles.handle(a)

    resolved = handles.resolve_arguments(
        {"id": "ref-1", "nested": [{"id": "ref-1"}], "text": "TEST ref-1 in words", "n": 3}
    )

    assert resolved == {
        "id": str(a),
        "nested": [{"id": str(a)}],
        "text": "TEST ref-1 in words",
        "n": 3,
    }


def test_an_unknown_handle_is_refused() -> None:
    with pytest.raises(UnknownHandleError) as raised:
        Handles().resolve_arguments({"id": "ref-4"})
    assert raised.value.handle == "ref-4"


@pytest.mark.parametrize("written", ["upper", "plain", "hex"])
def test_an_id_written_out_is_refused(written: str) -> None:
    # The model names objects by their handles only (ADR-0023 amendment, task 7.6).
    handles = Handles()
    id = new_id()
    handles.handle(id)
    text = {"upper": str(id).upper(), "plain": str(id), "hex": id.hex}[written]
    with pytest.raises(UnknownHandleError):
        handles.resolve_arguments({"id": text})


def test_redaction_leaves_handles_alone_but_not_every_uuid() -> None:
    # Why handles exist: identifier redaction takes some UUIDs for phone numbers (task 7.6).
    mangled = "01a1a135-0443-7348-b423-0e1264b32189"
    assert redact_identifiers(mangled) != mangled
    handles = [f"ref-{n}" for n in range(1, 2000)]
    assert redact_identifiers(" ".join(handles)) == " ".join(handles)
