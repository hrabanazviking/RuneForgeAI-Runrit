import pathlib, re
ROOT=pathlib.Path(__file__).resolve().parents[2]
WEB=ROOT/'runrit'/'media'/'web'
def read(n): return (WEB/n).read_text()
def blocks(css): return re.findall(r'([^{}]+)\{([^{}]*)\}', css)
def test_aspect_preserving_rule():
    css=read('viewer.css')
    assert 'object-fit: contain' in css or 'aspect-ratio' in css
    assert any('runrit-viewer__media' in s and ('object-fit: contain' in b or 'aspect-ratio' in b) for s,b in blocks(css))
def test_no_stretch_rule():
    css=read('viewer.css')
    for sel,body in blocks(css):
        if 'media' in sel:
            has_w=bool(re.search(r'(?<!max-)width\s*:\s*100%',body))
            has_h=bool(re.search(r'(?<!max-)height\s*:\s*100%',body))
            assert not (has_w and has_h), sel
def test_zoom_fill_no_distort():
    css=read('viewer.css')
    for sel,body in blocks(css):
        if 'zoom-fill' in sel and 'object-fit' in body:
            m=re.search(r'object-fit:\s*(\w+)',body); assert m.group(1) in ('cover','contain')
    assert '.zoom-fill' in css
def test_night_stage():
    css=read('viewer.css'); assert '#100d18' in css
    assert any('stage' in s and '#100d18' in b for s,b in blocks(css)) or 'background:var(--night)' in css or 'background:#100d18' in css.replace(' ','')
def test_viewer_html_elements():
    h=read('viewer.html')
    for needle in ['Take a copy','Share','Stones','Open in a new tab','{{alt}}','{{position}}','{{name}}','{{dimensions}}','{{size}}','runrit-viewer__alt','runrit-viewer__position']:
        assert needle in h, needle
def test_peek_and_js():
    js=read('viewer.js'); assert 'ArrowLeft' in js and 'ArrowRight' in js; assert 'Escape' in js; assert 'openPeek' in js and 'closePeek' in js; assert 'runritWalk' in js and 'runrit:walk' in js
    p=read('peek.html'); assert 'peek' in p and 'data-peek-close' in p
def test_no_external_urls():
    for f in WEB.iterdir():
        t=f.read_text(); assert 'http://' not in t and 'https://' not in t, f.name
def test_demo_three_pictures():
    d=read('viewer_demo.html'); assert d.count('data:image/svg+xml')>=3; assert 'WS-6' in d and 'proof' in d
    assert '900' in d and '1600' in d and '4000' in d
