from datetime import datetime, timedelta

import pytest

from runrit.media.gallery import FileRecord, WalkStep, card_model, media_place, walk

BASE = datetime(2026, 12, 18, 12, 0, 0)


def rec(file_id, name, kind, shelf="shelf-a", hours=0, alt_text=""):
    return FileRecord(
        file_id=file_id,
        name=name,
        kind=kind,
        shelf=shelf,
        owner="volmarr",
        last_carved=BASE + timedelta(hours=hours),
        size_bytes=100,
        alt_text=alt_text,
    )


def test_media_place_ordering_newest_first_and_markdown_excluded():
    old = rec("1", "old.png", "image", hours=1)
    new = rec("2", "new.mp3", "audio", hours=5)
    mid = rec("3", "mid.mp4", "video", hours=3)
    doc = rec("4", "note.md", "markdown", hours=9)
    result = media_place([old, doc, mid, new])
    assert [r.file_id for r in result] == ["2", "3", "1"]
    assert all(r.kind != "markdown" for r in result)


def test_media_place_ties_broken_by_name():
    b = rec("b", "b.png", "image", hours=2)
    a = rec("a", "a.png", "image", hours=2)
    assert [r.name for r in media_place([b, a])] == ["a.png", "b.png"]


def test_card_model_image():
    card = card_model(rec("1", "cat.png", "image", alt_text="A cat on a longship"))
    assert card["name"] == "cat.png"
    assert card["kind_word"] == "Picture"
    assert card["preview_kind"] == "picture"
    assert card["alt_text"] == "A cat on a longship"
    assert card["accessible_name"] == "A cat on a longship"


def test_card_model_audio():
    card = card_model(rec("2", "chant.mp3", "audio", alt_text="Chant recording"))
    assert card["kind_word"] == "Sound"
    assert card["preview_kind"] == "waveform"
    assert card["alt_text"] == "Chant recording"


def test_card_model_video():
    card = card_model(rec("3", "sea.mp4", "video", alt_text="Sea film"))
    assert card["kind_word"] == "Film"
    assert card["preview_kind"] == "poster"
    assert card["alt_text"] == "Sea film"


def shelf_records():
    # media_place order in shelf-a: 3 (h5), 2 (h3), 1 (h1)
    return [
        rec("1", "one.png", "image", shelf="shelf-a", hours=1),
        rec("2", "two.mp3", "audio", shelf="shelf-a", hours=3),
        rec("3", "three.mp4", "video", shelf="shelf-a", hours=5),
        rec("9", "other.png", "image", shelf="shelf-b", hours=9),
        rec("8", "doc.md", "markdown", shelf="shelf-a", hours=9),
    ]


def test_walk_middle():
    step = walk(shelf_records(), "shelf-a", "2")
    assert isinstance(step, WalkStep)
    assert step.current.file_id == "2"
    assert step.previous.file_id == "3"
    assert step.next.file_id == "1"
    assert step.position == "2 of 3"


def test_walk_first_end_has_no_previous():
    step = walk(shelf_records(), "shelf-a", "3")
    assert step.previous is None
    assert step.next.file_id == "2"
    assert step.position == "1 of 3"


def test_walk_last_end_has_no_next():
    step = walk(shelf_records(), "shelf-a", "1")
    assert step.next is None
    assert step.previous.file_id == "2"
    assert step.position == "3 of 3"


def test_walk_ignores_other_shelves_and_markdown():
    step = walk(shelf_records(), "shelf-b", "9")
    assert step.position == "1 of 1"
    assert step.previous is None and step.next is None
    with pytest.raises(ValueError):
        walk(shelf_records(), "shelf-a", "9")
    with pytest.raises(ValueError):
        walk(shelf_records(), "shelf-a", "8")


def test_walk_unknown_id_raises():
    with pytest.raises(ValueError):
        walk(shelf_records(), "shelf-a", "nope")


def test_walk_position_words_exact_format():
    records = [rec(str(i), f"f{i}.png", "image", shelf="s", hours=i) for i in range(12)]
    # newest first: id 11 is first, id 9 is third
    step = walk(records, "s", "9")
    assert step.position == "3 of 12"
