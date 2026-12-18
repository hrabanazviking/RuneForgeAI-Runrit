import math, subprocess, shutil, wave
import pytest
from PIL import Image
from runrit.media.probe import probe_bytes, probe_file, ProbeError

def img_bytes(fmt, size, mode='RGB', color=(120,40,200)):
    import io; buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format=fmt)
    return buf.getvalue()

@pytest.mark.parametrize('size', [(900,1600),(1600,900),(4000,800),(512,512),(16,16)])
def test_png_dimensions(size):
    info = probe_bytes(img_bytes('PNG', size))
    assert (info.kind, info.format) == ('image','png')
    assert (info.width, info.height) == size
    assert info.has_alpha is False

def test_png_alpha():
    info = probe_bytes(img_bytes('PNG', (64,32), mode='RGBA', color=(0,0,0,0)))
    assert info.has_alpha is True and (info.width, info.height) == (64,32)

@pytest.mark.parametrize('size', [(900,1600),(1600,900),(4000,800)])
def test_jpeg_dimensions(size):
    info = probe_bytes(img_bytes('JPEG', size))
    assert (info.kind, info.format) == ('image','jpeg')
    assert (info.width, info.height) == size

def test_gif_dimensions():
    info = probe_bytes(img_bytes('GIF', (320,240)))
    assert (info.format, info.width, info.height) == ('gif',320,240)

def test_webp_dimensions():
    info = probe_bytes(img_bytes('WEBP', (640,480)))
    assert (info.format, info.width, info.height) == ('webp',640,480)

def test_wav_duration(tmp_path):
    p = tmp_path/'tone.wav'
    with wave.open(str(p),'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b'\x00\x00' * 8000)  # exactly 1.0 s
    info = probe_file(p)
    assert (info.kind, info.format) == ('audio','wav')
    assert info.width is None and math.isclose(info.duration_s, 1.0, abs_tol=0.01)

def test_mp4_via_ffmpeg(tmp_path):
    if not shutil.which('ffmpeg'): pytest.skip('ffmpeg absent')
    p = tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-y','-f','lavfi','-i','color=c=blue:s=320x240:d=1','-pix_fmt','yuv420p',str(p)], capture_output=True, check=True)
    info = probe_file(p)
    assert info.kind == 'video' and info.format in ('mp4','mov')
    assert (info.width, info.height) == (320,240)
    assert info.duration_s is not None and 0.5 < info.duration_s < 1.6

def test_mp3_via_ffmpeg(tmp_path):
    if not shutil.which('ffmpeg'): pytest.skip('ffmpeg absent')
    p = tmp_path/'tone.mp3'
    subprocess.run(['ffmpeg','-y','-f','lavfi','-i','sine=frequency=440:duration=2',str(p)], capture_output=True, check=True)
    info = probe_file(p)
    assert (info.kind, info.format) == ('audio','mp3')
    assert info.duration_s is not None and 1.5 < info.duration_s < 2.6  # estimate, see probe docstring

def test_truncated_jpeg_raises():
    data = img_bytes('JPEG', (100,100))[:20]
    with pytest.raises(ProbeError): probe_bytes(data)

def test_random_bytes_raise():
    with pytest.raises(ProbeError): probe_bytes(bytes(range(256))*4)

def test_lying_extension(tmp_path):
    p = tmp_path/'photo.jpg'  # PNG bytes, .jpg name
    p.write_bytes(img_bytes('PNG', (111,222)))
    info = probe_file(p)
    assert info.format == 'png' and (info.width, info.height) == (111,222)

def test_empty_raises():
    with pytest.raises(ProbeError): probe_bytes(b'')
