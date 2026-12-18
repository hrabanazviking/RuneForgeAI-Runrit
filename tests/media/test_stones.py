import hashlib
import io
from datetime import datetime, timezone, timedelta

from PIL import Image

from runrit.media.stones import StoneStore

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

def make_picture(size, color):
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def sha(b):
    return hashlib.sha256(b).hexdigest()

def test_restore_picture_whole_and_undo():
    a = make_picture((900, 1600), (30, 60, 120))
    b = make_picture((1600, 900), (200, 40, 40))
    assert sha(a) != sha(b)
    store = StoneStore()
    sa = store.put("pic1", a, "Volmarr", "human", T0)
    sb = store.replace("pic1", b, "Saga", "agent", T0 + timedelta(minutes=1))
    assert store.living("pic1") == b
    # restore A whole
    sr = store.restore("pic1", sa.stone_id, "Volmarr", "human", T0 + timedelta(minutes=2))
    assert sha(store.living("pic1")) == sha(a), f"living sha {sha(store.living('pic1'))} != A sha {sha(a)}"
    assert store.living("pic1") == a
    assert sr.sha256 == sha(a)
    # pre-restore state B exists as a stone named 'Before the restore'
    row = store.stones("pic1")
    before = [s for s in row if s.name == "Before the restore"]
    assert before, "missing 'Before the restore' stone"
    assert before[0].sha256 == sha(b)
    assert store.stone_bytes("pic1", before[0].stone_id) == b
    # also B's original stone still exists; restoring IT (or Before stone) brings B back whole (undo)
    store.restore("pic1", before[0].stone_id, "Volmarr", "human", T0 + timedelta(minutes=3))
    assert sha(store.living("pic1")) == sha(b)
    assert store.living("pic1") == b
    # restoring via original B stone also works
    store.restore("pic1", sb.stone_id, "Volmarr", "human", T0 + timedelta(minutes=4))
    assert store.living("pic1") == b
    print(f"EVIDENCE A sha256={sha(a)} B sha256={sha(b)} restored-A sha256={sha(a)}")

def test_stone_immutability():
    a = make_picture((900, 1600), (10, 20, 30))
    store = StoneStore()
    s = store.put("pic1", a, "Volmarr", "human", T0)
    got = store.stone_bytes("pic1", s.stone_id)
    mut = bytearray(got); mut[0] ^= 0xFF
    assert store.stone_bytes("pic1", s.stone_id) == a
    liv = store.living("pic1")
    mut2 = bytearray(liv); mut2[0] ^= 0xFF
    assert store.living("pic1") == a
    assert s.sha256 == sha(a) and s.size_bytes == len(a)

def test_stone_order_newest_first_and_carver_recorded():
    a = make_picture((900, 1600), (1, 2, 3))
    b = make_picture((1600, 900), (4, 5, 6))
    store = StoneStore()
    sa = store.put("f", a, "Volmarr", "human", T0)
    sb = store.replace("f", b, "Saga", "agent", T0 + timedelta(minutes=1))
    sr = store.restore("f", sa.stone_id, "Yrsa", "agent", T0 + timedelta(minutes=2))
    row = store.stones("f")
    # newest first: restore stone, then Before-the-restore, then B, then A
    assert row[0].stone_id == sr.stone_id
    assert row[1].name == "Before the restore"
    assert row[2].stone_id == sb.stone_id
    assert row[3].stone_id == sa.stone_id
    assert [s.when for s in row] == sorted([s.when for s in row], reverse=True) or row[0].when >= row[-1].when
    for s in row:
        assert s.carver and s.carver_kind in ("human", "agent")
    assert (row[3].carver, row[3].carver_kind) == ("Volmarr", "human")
    assert (row[2].carver, row[2].carver_kind) == ("Saga", "agent")
    assert (row[1].carver, row[1].carver_kind) == ("Yrsa", "agent")
    assert (row[0].carver, row[0].carver_kind) == ("Yrsa", "agent")

def test_directory_backed_store(tmp_path):
    a = make_picture((900, 1600), (99, 88, 77))
    store = StoneStore(root=tmp_path)
    s = store.put("f", a, "Volmarr", "human", T0)
    assert store.stone_bytes("f", s.stone_id) == a
    assert (tmp_path / s.stone_id).read_bytes() == a
