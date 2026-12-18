"""Stdlib-only media prober for Runrit (WS-6).

Detects kind/format by MAGIC BYTES only (never filename extension) and parses
headers for dimensions / duration. Feeds the DESIGN.md 5.4 viewer bar:
name (caller), kind, dimensions/duration, size.

Honesty rules: corrupt or unknown data raises ProbeError; no dimension is
ever fabricated. MP3 duration is an ESTIMATE: it is computed by walking
MPEG audio frames and summing samples/sample-rate when frames parse, and
falls back to (audio bytes * 8 / first-frame bitrate). VBR files, Xing/LAME
headers and encoder delay can shift the result by a fraction of a second.
MP4 duration comes from mvhd (exact as stored); dimensions from the video
track's tkhd. No third-party imports -- this must run on a Pi.
"""
from __future__ import annotations
import struct
from dataclasses import dataclass
from pathlib import Path

class ProbeError(Exception):
    pass

@dataclass
class MediaInfo:
    kind: str            # 'image' | 'audio' | 'video'
    format: str          # 'png','jpeg','gif','webp','wav','mp3','mp4','mov'
    width: int | None = None
    height: int | None = None
    duration_s: float | None = None
    has_alpha: bool | None = None
    size_bytes: int | None = None

def _need(data, n, what):
    if len(data) < n:
        raise ProbeError(f'truncated {what}: need {n} bytes, have {len(data)}')

# ---------- PNG ----------
def _png(data):
    _need(data, 33, 'PNG')
    if data[12:16] != b'IHDR':
        raise ProbeError('PNG: first chunk is not IHDR')
    w, h = struct.unpack('>II', data[16:24])
    if w == 0 or h == 0:
        raise ProbeError('PNG: zero dimension in IHDR')
    color_type = data[25]
    has_alpha = color_type in (4, 6)
    if not has_alpha:  # tRNS chunk implies transparency
        pos = 8
        while pos + 8 <= len(data):
            ln, typ = struct.unpack('>I4s', data[pos:pos+8])
            if typ == b'tRNS':
                has_alpha = True; break
            if typ == b'IEND': break
            pos += 12 + ln
    return MediaInfo('image', 'png', w, h, None, has_alpha)

# ---------- JPEG ----------
_SOF = {0xC0,0xC1,0xC2,0xC3,0xC5,0xC6,0xC7,0xC9,0xCA,0xCB,0xCD,0xCE,0xCF}
def _jpeg(data):
    _need(data, 4, 'JPEG')
    pos = 2
    dims = None
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ProbeError(f'JPEG: expected marker at offset {pos}')
        while pos < len(data) and data[pos] == 0xFF: pos += 1
        if pos >= len(data): break
        marker = data[pos]; pos += 1
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            if marker == 0xD9: break
            continue
        _need(data, pos+2, 'JPEG segment')
        seglen = struct.unpack('>H', data[pos:pos+2])[0]
        if seglen < 2: raise ProbeError('JPEG: bad segment length')
        if marker in _SOF:
            _need(data, pos+7, 'JPEG SOF')
            h, w = struct.unpack('>HH', data[pos+3:pos+7])
            if w == 0 or h == 0: raise ProbeError('JPEG: zero dimension in SOF')
            dims = (w, h)  # dimensions alone are not a picture: the scan must exist
        if marker == 0xDA:
            if dims is None:
                raise ProbeError('JPEG: reached scan data (SOS) with no SOF marker')
            return MediaInfo('image', 'jpeg', dims[0], dims[1], None, False)
        pos += seglen
    if dims is not None:
        raise ProbeError('JPEG: header present but no scan data (truncated)')
    raise ProbeError('JPEG: no SOF marker found (truncated or corrupt)')

# ---------- GIF ----------
def _gif(data):
    _need(data, 13, 'GIF')
    w, h = struct.unpack('<HH', data[6:10])
    if w == 0 or h == 0: raise ProbeError('GIF: zero dimension')
    # Graphic Control Extension: 21 F9 04 packed ... ; transparent flag = packed&1
    alpha = False; i = 0
    while True:
        i = data.find(b'\x21\xf9\x04', i)
        if i < 0 or i + 4 >= len(data): break
        if data[i+3] & 1: alpha = True; break
        i += 1
    return MediaInfo('image', 'gif', w, h, None, alpha)

# ---------- WebP ----------
def _webp(data):
    _need(data, 21, 'WebP')
    chunk = data[12:16]
    if chunk == b'VP8X':
        _need(data, 30, 'WebP VP8X')
        flags = data[20]
        w = int.from_bytes(data[24:27], 'little') + 1
        h = int.from_bytes(data[27:30], 'little') + 1
        return MediaInfo('image', 'webp', w, h, None, bool(flags & 0x10))
    if chunk == b'VP8 ':
        _need(data, 30, 'WebP VP8')
        if data[23:26] != b'\x9d\x01\x2a': raise ProbeError('WebP VP8: bad keyframe magic')
        w = struct.unpack('<H', data[26:28])[0] & 0x3FFF
        h = struct.unpack('<H', data[28:30])[0] & 0x3FFF
        return MediaInfo('image', 'webp', w, h, None, False)
    if chunk == b'VP8L':
        _need(data, 25, 'WebP VP8L')
        if data[20] != 0x2F: raise ProbeError('WebP VP8L: bad signature byte')
        bits = int.from_bytes(data[21:25], 'little')
        w = (bits & 0x3FFF) + 1; h = ((bits >> 14) & 0x3FFF) + 1
        alpha = bool((bits >> 28) & 1)
        return MediaInfo('image', 'webp', w, h, None, alpha)
    raise ProbeError(f'WebP: unknown chunk {chunk!r}')

# ---------- WAV ----------
def _wav(data):
    _need(data, 44, 'WAV')
    byte_rate = None; data_size = None; pos = 12
    while pos + 8 <= len(data):
        typ = data[pos:pos+4]; ln = struct.unpack('<I', data[pos+4:pos+8])[0]
        body = pos + 8
        if typ == b'fmt ':
            _need(data, body+16, 'WAV fmt')
            byte_rate = struct.unpack('<I', data[body+8:body+12])[0]
        elif typ == b'data':
            data_size = ln if ln <= len(data)-body else len(data)-body
            if byte_rate: break
        pos = body + ln + (ln & 1)
    if byte_rate is None or data_size is None:
        raise ProbeError('WAV: missing fmt or data chunk')
    if byte_rate == 0: raise ProbeError('WAV: zero byte rate')
    return MediaInfo('audio', 'wav', None, None, data_size/byte_rate, None)

# ---------- MP3 ----------
_BR_V1_L3 = [0,32,40,48,56,64,80,96,112,128,160,192,224,256,320,0]
_BR_V2_L3 = [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0]
_SR = {3:[44100,48000,32000],2:[22050,24000,16000],0:[11025,12000,8000]}  # ver bits: 3=MPEG1,2=MPEG2,0=MPEG2.5
def _mp3(data):
    start = 0
    if data[:3] == b'ID3':
        _need(data, 10, 'MP3 ID3')
        size = 0
        for b in data[6:10]: size = (size << 7) | (b & 0x7F)
        start = 10 + size + (10 if data[5] & 0x10 else 0)
    pos = start; total_samples = 0; sample_rate = None; first_br = None; frames = 0
    while pos + 4 <= len(data) and frames < 200000:
        if data[pos] != 0xFF or (data[pos+1] & 0xE0) != 0xE0:
            nxt = data.find(b'\xff', pos+1)
            if nxt < 0: break
            pos = nxt; continue
        hdr = struct.unpack('>I', data[pos:pos+4])[0]
        ver = (hdr >> 19) & 3; layer = (hdr >> 17) & 3
        bri = (hdr >> 12) & 0xF; sri = (hdr >> 10) & 3; pad = (hdr >> 9) & 1
        if ver == 1 or layer == 0 or bri in (0, 15) or sri == 3:
            pos += 1; continue
        sr = _SR[ver][sri]
        # Only Layer III fully supported for frame walking; others use bitrate fallback.
        if layer != 1:  # bits: 1 = Layer III
            br = (_BR_V1_L3 if ver == 3 else _BR_V2_L3)[bri] if layer == 1 else 0
            pos += 1; continue
        br = (_BR_V1_L3 if ver == 3 else _BR_V2_L3)[bri]
        if first_br is None: first_br, sample_rate = br*1000, sr
        if ver == 3:
            flen = (144 * br * 1000 // sr) + pad; samples = 1152
        else:
            flen = (72 * br * 1000 // sr) + pad; samples = 576
        if flen < 4: pos += 1; continue
        total_samples += samples; frames += 1; pos += flen
    if frames and sample_rate:
        return MediaInfo('audio', 'mp3', None, None, total_samples/sample_rate, None)
    if first_br:
        return MediaInfo('audio', 'mp3', None, None, (len(data)-start)*8/first_br, None)
    raise ProbeError('MP3: no valid MPEG audio frames found')

# ---------- MP4 / MOV ----------
def _boxes(data, start, end):
    pos = start
    while pos + 8 <= end:
        size, typ = struct.unpack('>I4s', data[pos:pos+8])
        hdr = 8
        if size == 1:
            if pos + 16 > end: break
            size = struct.unpack('>Q', data[pos+8:pos+16])[0]; hdr = 16
        elif size == 0: size = end - pos
        if size < hdr or pos + size > end + 8: 
            if pos + size > len(data): break
        yield pos, size, typ, hdr
        if size <= 0: break
        pos += size

def _mp4(data):
    _need(data, 16, 'MP4')
    fmt = 'mov' if data[8:12] == b'qt  ' else 'mp4'
    duration = None; width = height = None
    moov = None
    for pos, size, typ, hdr in _boxes(data, 0, len(data)):
        if typ == b'moov': moov = (pos+hdr, pos+size); break
    if moov is None: raise ProbeError('MP4: no moov box (truncated or not MP4)')
    traks = []
    for pos, size, typ, hdr in _boxes(data, moov[0], min(moov[1], len(data))):
        body = pos + hdr
        if typ == b'mvhd':
            ver = data[body]
            if ver == 1:
                timescale, dur = struct.unpack('>IQ', data[body+20:body+32])
            else:
                timescale, dur = struct.unpack('>II', data[body+12:body+20])
            if timescale: duration = dur / timescale
        elif typ == b'trak':
            traks.append((body, pos+size))
    fallback = None
    for tstart, tend in traks:
        tk = None; is_video = False
        for pos, size, typ, hdr in _boxes(data, tstart, min(tend, len(data))):
            if typ == b'tkhd' and size >= 8:
                raw_w, raw_h = struct.unpack('>II', data[pos+size-8:pos+size])
                tk = (raw_w >> 16, raw_h >> 16)
            if typ == b'mdia':
                for p2, s2, t2, h2 in _boxes(data, pos+hdr, min(pos+size, len(data))):
                    if t2 == b'hdlr' and data[p2+h2+8:p2+h2+12] == b'vide': is_video = True
        if tk:
            if fallback is None and tk != (0,0): fallback = tk
            if is_video and tk != (0,0): width, height = tk; break
    if width is None and fallback: width, height = fallback
    return MediaInfo('video', fmt, width, height, duration, None)

# ---------- dispatch ----------
def probe_bytes(data: bytes) -> MediaInfo:
    if not isinstance(data, (bytes, bytearray)) or len(data) < 4:
        raise ProbeError('probe: data too short or not bytes')
    data = bytes(data)
    if data[:8] == b'\x89PNG\r\n\x1a\n': info = _png(data)
    elif data[:2] == b'\xff\xd8': info = _jpeg(data)
    elif data[:6] in (b'GIF87a', b'GIF89a'): info = _gif(data)
    elif data[:4] == b'RIFF' and data[8:12] == b'WEBP': info = _webp(data)
    elif data[:4] == b'RIFF' and data[8:12] == b'WAVE': info = _wav(data)
    elif data[:3] == b'ID3' or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0): info = _mp3(data)
    elif len(data) >= 8 and data[4:8] in (b'ftyp', b'styp', b'moov', b'mdat', b'free', b'skip', b'wide', b'pnot'):
        info = _mp4(data)
    else:
        raise ProbeError('probe: unknown format (no recognised magic bytes)')
    info.size_bytes = len(data)
    return info

def probe_file(path) -> MediaInfo:
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        raise ProbeError(f'probe: cannot read {p}: {e}') from e
    return probe_bytes(data)
