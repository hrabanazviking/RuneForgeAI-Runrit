import pytest

from runrit.media.routing import UploadItem, batch_report, classify_name, retry_list, route_for


@pytest.mark.parametrize("kind", ["image", "audio", "video"])
def test_media_kinds_open_viewer(kind):
    assert route_for(kind) == "viewer"


def test_markdown_opens_editor():
    assert route_for("markdown") == "editor"


@pytest.mark.parametrize("kind", ["pdf", "", "text", "IMAGE", None])
def test_unknown_kind_raises(kind):
    with pytest.raises(ValueError):
        route_for(kind)


@pytest.mark.parametrize("name,expected", [
    ("notes.md", "markdown"), ("notes.markdown", "markdown"),
    ("a.png", "image"), ("a.jpg", "image"), ("a.jpeg", "image"),
    ("a.gif", "image"), ("a.webp", "image"), ("a.svg", "image"),
    ("a.wav", "audio"), ("a.mp3", "audio"), ("a.ogg", "audio"), ("a.flac", "audio"),
    ("a.mp4", "video"), ("a.webm", "video"), ("a.mov", "video"),
    ("PHOTO.JPG", "image"), ("Song.MP3", "audio"),
])
def test_classify_name_table(name, expected):
    assert classify_name(name) == expected


@pytest.mark.parametrize("name", ["a.txt", "a.pdf", "noext", "", "archive.tar.gz"])
def test_classify_name_unknown_is_none(name):
    assert classify_name(name) is None


def test_batch_all_ok():
    items = [UploadItem("a.md", True), UploadItem("b.png", True)]
    r = batch_report(items)
    assert r["succeeded"] == ["a.md", "b.png"]
    assert r["failed"] == []
    assert r["summary"] == "2 added"
    assert retry_list(items) == []


def test_batch_all_failed():
    items = [UploadItem("a.png", False, "too large"), UploadItem("b.mp3", False, "store unreachable")]
    r = batch_report(items)
    assert r["succeeded"] == []
    assert r["failed"] == [{"name": "a.png", "cause": "too large"}, {"name": "b.mp3", "cause": "store unreachable"}]
    assert r["summary"] == "0 added, 2 failed"
    assert retry_list(items) == ["a.png", "b.mp3"]


def test_batch_mixed_successes_stay_succeeded():
    items = [UploadItem("a.md", True), UploadItem("b.png", False, "corrupt header"), UploadItem("c.mp4", True), UploadItem("d.wav", True)]
    r = batch_report(items)
    assert r["succeeded"] == ["a.md", "c.mp4", "d.wav"]
    assert r["failed"] == [{"name": "b.png", "cause": "corrupt header"}]
    assert r["summary"] == "3 added, 1 failed"
    assert retry_list(items) == ["b.png"]


def test_batch_empty():
    r = batch_report([])
    assert r["succeeded"] == [] and r["failed"] == [] and r["summary"] == "0 added"
    assert retry_list([]) == []
