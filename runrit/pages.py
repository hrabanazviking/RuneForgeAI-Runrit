import html as _html


def esc(s):
    return _html.escape(str(s if s is not None else ""), quote=True)


_STYLE = """body{background:#0d0b12;color:#e8e0cf;font-family:Georgia,serif;margin:0;padding:2rem}main{max-width:26rem;margin:3rem auto;background:#17121f;padding:2rem;border:1px solid #7c5cbf;border-radius:8px}a{color:#b79ced}label{display:block;margin-top:1rem;font-weight:bold}input[type=text],input[type=password]{width:100%;padding:.6rem;margin-top:.3rem;box-sizing:border-box;background:#0d0b12;color:#e8e0cf;border:1px solid #7c5cbf;border-radius:4px}button[type=submit]{width:100%;margin-top:1.5rem;padding:.7rem;background:#7c5cbf;color:#fff;border:0;border-radius:4px;font-size:1rem;cursor:pointer}.error{color:#ff9d9d;border:1px solid #ff9d9d;padding:.6rem;border-radius:4px}.eye{margin-top:.4rem;background:none;border:1px solid #7c5cbf;color:#e8e0cf;border-radius:4px;padding:.3rem .6rem;cursor:pointer}nav{margin-bottom:1rem}nav a{margin-right:1em}"""



def page(title, body):
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{esc(title)}</title><style>{_STYLE}</style></head>"
            f"<body><main>{body}</main></body></html>")


_EYE_JS = """<script>function togglePw(btn){var f=document.getElementById('password');if(f.type==='password'){f.type='text';btn.textContent='Hide';}else{f.type='password';btn.textContent='Show';}}</script>"""


def login_page(*, founding, error=None, hall_name=""):
    err = f'<p class="error" role="alert">{esc(error)}</p>' if error else ""
    if founding:
        heading = "Found the hall"
        button = "Found the hall"
        extra = ('<label for="password2">Password again</label>'
                 '<input type="password" id="password2" name="password2" value="" autocomplete="new-password">')
        remember = ""
    else:
        heading = "Rúnrit"
        button = "Enter the hall"
        extra = ""
        remember = ('<label><input type="checkbox" name="remember" checked> '
                    'Remember this device</label>')
    body = f"""<h1>{esc(heading)}</h1>{err}
<form method="post" action="/login">
<label for="hall_name">Hall-name</label>
<input type="text" id="hall_name" name="hall_name" value="{esc(hall_name)}" autocomplete="username">
<label for="password">Password</label>
<input type="password" id="password" name="password" value="" autocomplete="current-password">
<button type="button" class="eye" onclick="togglePw(this)" aria-label="Show or hide password">Show</button>
{extra}{remember}
<button type="submit">{esc(button)}</button>
</form>
<p>Agents: do not knock here. Your door is the pass-rune door — POST /agent/session.</p>
{_EYE_JS}"""
    return page(heading, body)


def first_entry_page(*, error=None):
    err = f'<p class="error" role="alert">{esc(error)}</p>' if error else ""
    body = f"""<h1>First entry — set your password</h1>{err}
<p>Your warden set a first password for you. Choose your own before you enter the hall.</p>
<form method="post" action="/first-entry">
<label for="password">Password</label>
<input type="password" id="password" name="password" value="" autocomplete="new-password">
<button type="button" class="eye" onclick="togglePw(this)" aria-label="Show or hide password">Show</button>
<label for="password2">Password again</label>
<input type="password" id="password2" name="password2" value="" autocomplete="new-password">
<button type="submit">Enter the hall</button>
</form>{_EYE_JS}"""
    return page("First entry", body)
