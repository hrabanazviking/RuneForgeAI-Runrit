import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.media.alttext import (
    EMPTY_ALT_MESSAGE,
    MAX_ALT_LENGTH,
    ROLES,
    Holder,
    MendRecord,
    can_mend,
    display_alt,
    mend,
)

WHEN = "2026-12-18T13:00:00"
FALLBACK = "No description yet \u2014 add one so every traveller knows this picture."


# --- permission matrix -------------------------------------------------

def test_roles_ladder_exact():
    assert ROLES == ("reader", "rune-keeper", "steward", "owner")

@pytest.mark.parametrize("role,allowed", [
    ("reader", False),
    ("rune-keeper", True),
    ("steward", True),
    ("owner", True),
])
def test_can_mend_matrix(role, allowed):
    assert can_mend(role) is allowed

def test_can_mend_unknown_role_refused():
    assert can_mend("nobody") is False
    assert can_mend("") is False

def test_reader_mend_refused():
    with pytest.raises(PermissionError):
        mend(Holder("Runa", "human", "reader"), "old", "new words", WHEN, name="pic.jpg")

@pytest.mark.parametrize("role", ["rune-keeper", "steward", "owner"])
def test_privileged_human_mend_allowed(role):
    rec = mend(Holder("Runa", "human", role), "old", "A longship at dawn", WHEN, name="pic.jpg")
    assert isinstance(rec, MendRecord)
    assert rec.new_alt == "A longship at dawn"

def test_agent_with_reader_role_refused():
    with pytest.raises(PermissionError):
        mend(Holder("Saga", "agent", "reader"), "old", "new words", WHEN, name="pic.jpg")

def test_agent_with_rune_keeper_allowed_and_kind_recorded():
    rec = mend(Holder("Saga", "agent", "rune-keeper"), "old", "A longship at dawn", WHEN, name="pic.jpg")
    assert rec.kind == "agent"
    assert rec.mender == "Saga"

def test_holder_rejects_bad_kind_and_role():
    with pytest.raises(ValueError):
        Holder("X", "robot", "reader")
    with pytest.raises(ValueError):
        Holder("X", "human", "emperor")


# --- display -----------------------------------------------------------

def test_display_shows_alt_text_itself():
    assert display_alt("pic.jpg", "A longship at dawn") == "A longship at dawn"

def test_display_fallback_words_exact():
    assert EMPTY_ALT_MESSAGE == FALLBACK
    assert display_alt("pic.jpg", "") == FALLBACK
    assert display_alt("pic.jpg", None) == FALLBACK
    assert display_alt("pic.jpg", "   ") == FALLBACK

def test_display_fallback_is_not_the_filename():
    assert "pic.jpg" not in display_alt("pic.jpg", "")


# --- mend: happy path, audit, validation --------------------------------

def test_mend_happy_path_audit_fields():
    rec = mend(Holder("Runa", "human", "steward"), "old words", "new words", WHEN, name="pic.jpg")
    assert rec.mender == "Runa"
    assert rec.mender_name == "Runa"
    assert rec.kind == "human"
    assert rec.when == WHEN
    assert rec.old_alt == "old words"
    assert rec.old == "old words"
    assert rec.new_alt == "new words"
    assert rec.new == "new words"
    assert rec.name == "pic.jpg"

def test_mend_record_is_frozen():
    rec = mend(Holder("Runa", "human", "owner"), "", "words", WHEN, name="pic.jpg")
    with pytest.raises(FrozenInstanceError):
        rec.new_alt = "other"

def test_mend_strips_surrounding_whitespace():
    rec = mend(Holder("Runa", "human", "rune-keeper"), "", "  A longship at dawn. \n", WHEN, name="pic.jpg")
    assert rec.new_alt == "A longship at dawn."

def test_mend_over_limit_rejected_and_limit_named():
    with pytest.raises(ValueError) as exc:
        mend(Holder("Runa", "human", "steward"), "", "x" * (MAX_ALT_LENGTH + 1), WHEN, name="pic.jpg")
    assert str(MAX_ALT_LENGTH) in str(exc.value)
    assert MAX_ALT_LENGTH == 1000

def test_mend_at_limit_allowed():
    rec = mend(Holder("Runa", "human", "steward"), "", "x" * MAX_ALT_LENGTH, WHEN, name="pic.jpg")
    assert len(rec.new_alt) == MAX_ALT_LENGTH

def test_mend_filename_as_alt_rejected_case_insensitive():
    for bad in ("pic.jpg", "PIC.JPG", "  Pic.Jpg  "):
        with pytest.raises(ValueError):
            mend(Holder("Runa", "human", "steward"), "", bad, WHEN, name="pic.jpg")

def test_mend_filename_as_alt_rejected_via_file_name_kwarg():
    with pytest.raises(ValueError):
        mend(Holder("Runa", "human", "steward"), "", "pic.jpg", WHEN, file_name="pic.jpg")

def test_mend_description_mentioning_filename_allowed():
    rec = mend(Holder("Runa", "human", "steward"), "", "The ship in pic.jpg at dawn", WHEN, name="pic.jpg")
    assert rec.new_alt == "The ship in pic.jpg at dawn"

def test_mend_permission_checked_before_validation():
    with pytest.raises(PermissionError):
        mend(Holder("Runa", "human", "reader"), "", "x" * 2000, WHEN, name="pic.jpg")
