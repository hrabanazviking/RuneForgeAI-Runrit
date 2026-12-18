import math
from datetime import datetime, timezone

from runrit.pages import login_page, first_entry_page
from runrit.web import Response, html, redirect


def _locked_message(locked_until):
    try:
        raw = str(locked_until).strip() if locked_until else ""
        if not raw:
            raise ValueError("missing locked_until")
        until_dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if until_dt.tzinfo is None:
            until_dt = until_dt.replace(tzinfo=timezone.utc)
        until_dt = until_dt.astimezone(timezone.utc)
    except Exception:
        return "Too many failed tries — this door is locked for a little while. Wait for the lock to lift, then try again."
    seconds = (until_dt - datetime.now(timezone.utc)).total_seconds()
    until_hhmm = until_dt.strftime("%H:%M")
    if seconds < 120:
        phrase = "about a minute"
    else:
        minutes = math.ceil(seconds / 60)
        phrase = f"about {minutes} more minutes"
    return f"Too many failed tries — this door is locked for {phrase} (until {until_hhmm}). Wait for the lock to lift, then try again."


def _cookie_header(ctx, token, remember):
    parts = [f"runrit_session={token}", "Path=/", "HttpOnly", "SameSite=Lax"]
    if remember:
        parts.append(f"Max-Age={int(ctx.cfg.session_days) * 86400}")
    if getattr(ctx.cfg, "cookie_secure", False):
        parts.append("Secure")
    return "; ".join(parts)


def _with_cookie(resp, header):
    resp.headers["Set-Cookie"] = header
    return resp


def get_login(ctx):
    if ctx.accounts.count_accounts() == 0:
        return html(login_page(founding=True))
    if ctx.account is not None:
        return redirect("/account")
    return html(login_page(founding=False))


def post_login(ctx):
    form = ctx.form
    hall_name = form.get("hall_name", "")
    password = form.get("password", "")
    if ctx.accounts.count_accounts() == 0:
        password2 = form.get("password2", "")
        if password != password2:
            return html(login_page(founding=True, error="The two passwords do not match — type them again.", hall_name=hall_name))
        try:
            account = ctx.accounts.founding(hall_name, password)
        except ValueError as e:
            return html(login_page(founding=True, error=str(e), hall_name=hall_name))
        token = ctx.sessions.create(account.id, user_agent=ctx.user_agent, remember=True)
        return _with_cookie(redirect("/account"), _cookie_header(ctx, token, True))
    result = ctx.accounts.authenticate(hall_name, password, threshold=ctx.cfg.lockout_threshold, lockout_minutes=ctx.cfg.lockout_minutes)
    status = getattr(result, "status", None)
    if status == "ok":
        account = result.account
        ctx.accounts.touch_last_seen(account.id)
        remember = "remember" in form
        token = ctx.sessions.create(account.id, user_agent=ctx.user_agent, remember=remember)
        dest = "/first-entry" if getattr(account, "must_change", False) else "/account"
        return _with_cookie(redirect(dest), _cookie_header(ctx, token, remember))
    if status == "unknown_name":
        msg = "No hall-name by that name — check the letters and try again."
    elif status == "wrong_password":
        msg = "That password does not match this hall-name — check the letters and try again."
    elif status == "locked":
        msg = _locked_message(getattr(result, 'locked_until', ''))
    elif status == "closed":
        msg = "That seat is closed — ask a warden of the hall."
    else:
        msg = "That password does not match this hall-name — check the letters and try again."
    return html(login_page(founding=False, error=msg, hall_name=hall_name))


def get_logout(ctx):
    if ctx.session_token:
        ctx.sessions.revoke(ctx.session_token)
    resp = redirect("/login")
    resp.headers["Set-Cookie"] = "runrit_session=; Path=/; Max-Age=0"
    return resp


def get_first_entry(ctx):
    if ctx.account is None:
        return redirect("/login")
    if not getattr(ctx.account, "must_change", False):
        return redirect("/account")
    return html(first_entry_page())


def post_first_entry(ctx):
    if ctx.account is None:
        return redirect("/login")
    password = ctx.form.get("password", "")
    password2 = ctx.form.get("password2", "")
    if password != password2:
        return html(first_entry_page(error="The two passwords do not match — type them again."))
    try:
        ctx.accounts.set_password(ctx.account.id, password, must_change=False)
    except ValueError as e:
        return html(first_entry_page(error=str(e)))
    return redirect("/account")


def routes():
    return [("GET", "/login", get_login), ("POST", "/login", post_login), ("GET", "/logout", get_logout), ("GET", "/first-entry", get_first_entry), ("POST", "/first-entry", post_first_entry)]
