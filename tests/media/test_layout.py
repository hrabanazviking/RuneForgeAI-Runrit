import random
from fractions import Fraction
import pytest
from runrit.media.layout import fit_box, actual_box, fill_box, aspect_of, viewer_bar

SHAPES = [(900,1600),(1600,900),(4000,800),(800,800),(16,16)]
VIEWS = [(820,1180),(1180,820),(1440,900),(1920,1080)]

def assert_aspect_within_1px(sw, sh, w, h):
    # Each displayed axis is within 1 px of the exact-aspect value for the other axis.
    assert abs(w * sh - h * sw) < max(sw, sh)  # <1px error scaled by source
    # The fitted axis is exact and the other is floor/ceil of the exact-aspect
    # value, i.e. within 1 px. (A symmetric round-trip check would be wrong:
    # for a 26:1 source, 1 px on the short axis is ~26 px on the long axis.)
    assert h in ((w * sh) // sw, -(-(w * sh) // sw)) or w in ((h * sw) // sh, -(-(h * sw) // sh))

@pytest.mark.parametrize('sw,sh', SHAPES)
@pytest.mark.parametrize('vw,vh', VIEWS)
def test_fit_invariants(sw, sh, vw, vh):
    w, h = fit_box(sw, sh, vw, vh)
    assert 1 <= w <= vw and 1 <= h <= vh
    assert w == vw or h == vh  # largest: touches viewport on one axis
    assert_aspect_within_1px(sw, sh, w, h)

@pytest.mark.parametrize('sw,sh', SHAPES)
@pytest.mark.parametrize('vw,vh', VIEWS)
def test_fill_invariants(sw, sh, vw, vh):
    w, h = fill_box(sw, sh, vw, vh)
    assert w >= vw and h >= vh
    assert w == vw or h == vh  # smallest covering: touches on one axis
    assert_aspect_within_1px(sw, sh, w, h)

@pytest.mark.parametrize('sw,sh', SHAPES)
def test_actual(sw, sh):
    assert actual_box(sw, sh) == (sw, sh)
    assert aspect_of(sw, sh) == Fraction(sw, sh)

def test_random_sweep():
    rng = random.Random(20261218)
    for _ in range(500):
        sw = rng.randint(1, 5000); sh = rng.randint(1, 5000)
        vw = rng.randint(1, 3000); vh = rng.randint(1, 3000)
        w, h = fit_box(sw, sh, vw, vh)
        assert 1 <= w <= vw and 1 <= h <= vh
        assert_aspect_within_1px(sw, sh, w, h)
        w, h = fill_box(sw, sh, vw, vh)
        assert w >= vw and h >= vh
        assert_aspect_within_1px(sw, sh, w, h)

@pytest.mark.parametrize('args', [(0,100,100,100),(-1,100,100,100),(100,0,100,100),(100,100,0,100),(100,100,100,-5)])
def test_fit_rejects_nonpositive(args):
    with pytest.raises(ValueError): fit_box(*args)
    with pytest.raises(ValueError): fill_box(*args)

def test_actual_and_aspect_reject():
    with pytest.raises(ValueError): actual_box(0, 10)
    with pytest.raises(ValueError): aspect_of(10, 0)

def test_viewer_bar_picture():
    bar = viewer_bar({'name':'portrait.jpg','kind':'image','width':900,'height':1600,'duration_s':None,'size_bytes':int(1.2*1024*1024)})
    assert bar['name'] == 'portrait.jpg'
    assert bar['kind'] == 'Picture'
    assert bar['dimensions'] == '900 \u00d7 1600 px'
    assert bar['size'] == '1.2 MB'

def test_viewer_bar_kinds_and_duration():
    assert viewer_bar({'name':'a.mp3','kind':'audio','width':None,'height':None,'duration_s':3,'size_bytes':512})['kind'] == 'Sound'
    bar = viewer_bar({'name':'a.mp3','kind':'audio','width':None,'height':None,'duration_s':3,'size_bytes':512})
    assert bar['dimensions'] == '0:03' and bar['size'] == '512 B'
    bar = viewer_bar({'name':'v.mp4','kind':'video','width':1920,'height':1080,'duration_s':65,'size_bytes':2048})
    assert bar['kind'] == 'Film' and bar['duration'] == '1:05'
    assert viewer_bar({'name':'s','kind':'sound','duration_s':65,'size_bytes':1536})['dimensions'] == '1:05'

def test_viewer_bar_size_words():
    assert viewer_bar({'name':'x','kind':'image','width':16,'height':16,'size_bytes':1024})['size'] == '1 KB'
    assert viewer_bar({'name':'x','kind':'image','width':16,'height':16,'size_bytes':5*1024*1024})['size'] == '5 MB'
