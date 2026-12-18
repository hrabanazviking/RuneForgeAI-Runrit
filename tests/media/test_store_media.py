"""WS-6 live wiring tests: store_media over a real temp-dir WS-2 Store."""
import os
import struct
import sys
import tempfile
import time
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from runrit.store import Store
from runrit.media.store_media import list_media


def _png(w, h):
    def chunk(typ, data):
        c = struct.pack(">I", len(data)) + typ + data
        return c + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x00" * (w * 3) for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _wav(seconds=1, rate=8000):
    frames = b"\x00\x00" * int(seconds * rate)
    hdr = (b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVEfmt "
           + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
           + b"data" + struct.pack("<I", len(frames)))
    return hdr + frames


class StoreMediaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(self.tmp)

    def test_lists_only_media_by_probe(self):
        self.store.create("hall/notes.md", b"# words\n", owner="wanda")
        self.store.create("hall/pic.png", _png(4, 3), owner="wanda")
        self.store.create("hall/tone.wav", _wav(), owner="wanda")
        kinds = {e.name: e.kind for e in list_media(self.store)}
        self.assertEqual(kinds, {"pic.png": "image", "tone.wav": "audio"})

    def test_probe_dimensions_come_from_bytes(self):
        self.store.create("pic.png", _png(7, 5))
        (entry,) = list_media(self.store)
        self.assertEqual((entry.info.width, entry.info.height), (7, 5))
        self.assertEqual(entry.info.format, "png")

    def test_extension_lies_bytes_win(self):
        self.store.create("lying.png", _wav())
        (entry,) = list_media(self.store)
        self.assertEqual(entry.kind, "audio")

    def test_corrupt_media_is_left_out(self):
        self.store.create("broken.png", b"not a png at all")
        self.assertEqual(list_media(self.store), [])

    def test_gallery_ordering_newest_first(self):
        self.store.create("a.png", _png(2, 2))
        time.sleep(0.02)
        self.store.create("b.png", _png(2, 2))
        self.assertEqual([e.name for e in list_media(self.store)],
                         ["b.png", "a.png"])


if __name__ == "__main__":
    unittest.main()
