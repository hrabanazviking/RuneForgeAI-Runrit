"""My Account and the warden register (DESIGN \u00a75.5, \u00a79.1, \u00a79.2).

Handlers take a RequestContext (see runrit.web) and return a Response.
All user input is escaped via runrit.pages.esc before rendering.
"""

from __future__ import annotations

from runrit.accounts import DuplicateName
from runrit.pages import esc, page
from runrit.web import html, redirect

COOKIE_NAME = "runrit_session"

# The way onward, carried at the head of every account page: these pages
# are rendered through runrit.pages.page, whose shell has no chrome.
_NAV = ("<nav><a href=\"/\">The hall</a>"
        "<a href=\"/account\">My account</a>"
        "<a href=\"/logout\">Sign out</a></nav>")


# ---------------------------------------------------------------- helpers

def _form_get(ctx, name, default=""):
    form = getattr(ctx, "form", None) or {}
    try:
        value = form.get(name, default)
    except AttributeError:
        return default
    if isinstance(value, (list, tuple)):
        return value[0] if value else default
    return default if value is None else value


def _checkbox(ctx, name):
    form = getattr(ctx, "form", None) or {}
    try:
        if name not in form:
            return False
        value = form.get(name)
    except TypeError:
        return False
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    if value is True:
        return True
    return str(value).strip().lower() in ("on", "true", "1", "yes")


def _bad_request(message):
    body = f"<h1>Bad request</h1><p>{esc(message)}</p>"
    return html(page("Bad request", _NAV + body), status=400)


def _wardens_only():
    body = ("<h1>Wardens only</h1>"
            "<p>this register is kept by the hall's wardens.</p>")
    return html(page("Wardens only", _NAV + body), status=403)


def _parse_account_id(ctx):
    raw = _form_get(ctx, "account_id", "")
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _session_cookie(token, cfg=None):
    parts = [f"{COOKIE_NAME}={token}", "Path=/", "HttpOnly", "SameSite=Lax"]
    if cfg is not None and getattr(cfg, "cookie_secure", False):
        parts.append("Secure")
    days = getattr(cfg, "session_days", 30) if cfg is not None else 30
    try:
        parts.append(f"Max-Age={int(days) * 86400}")
    except (TypeError, ValueError):
        pass
    return "; ".join(parts)


def _clear_cookie():
    return f"{COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"


def _set_header(response, name, value):
    headers = getattr(response, "headers", None)
    if isinstance(headers, dict):
        headers[name] = value
    return response


# ---------------------------------------------------------------- My account

def _account_page(ctx, notice=None, error=None):
    account = ctx.account
    parts = [_NAV, "<h1>My account</h1>"]
    parts.append('<p><a href="/">Back to the hall</a></p>')
    if notice:
        parts.append(f'<p class="notice">{esc(notice)}</p>')
    if error:
        parts.append(f'<p class="error">{esc(error)}</p>')
    parts.append(f"<p>Hall-name: {esc(account.hall_name)}</p>")
    parts.append(
        "<h2>Display name</h2>"
        '<form method="post" action="/account/display-name">'
        '<label for="display_name">Display name</label> '
        f'<input id="display_name" name="display_name" type="text" '
        f'value="{esc(account.display_name or "")}"> '
        '<button type="submit">Change display name</button>'
        "</form>"
    )
    parts.append(
        "<h2>Password</h2>"
        '<form method="post" action="/account/password">'
        '<label for="current_password">Current password</label> '
        '<input id="current_password" name="current_password" '
        'type="password" autocomplete="current-password"><br>'
        '<label for="new_password">New password</label> '
        '<input id="new_password" name="new_password" '
        'type="password" autocomplete="new-password"><br>'
        '<label for="new_password2">New password again</label> '
        '<input id="new_password2" name="new_password2" '
        'type="password" autocomplete="new-password"><br>'
        '<button type="submit">Change password</button>'
        "</form>"
    )
    # Sessions, in words.
    parts.append("<h2>My sessions</h2>")
    sessions = []
    if ctx.sessions is not None:
        sessions = ctx.sessions.list_for_account(account.id) or []
    if sessions:
        items = []
        for info in sessions:
            line = (f"Signed in {esc(str(info.created_at))} \u00b7 "
                    f"until {esc(str(info.expires_at))}")
            if getattr(info, "user_agent", ""):
                line += f" \u00b7 {esc(info.user_agent)}"
            items.append(f"<li>{line}</li>")
        parts.append("<ul>" + "".join(items) + "</ul>")
        parts.append("<p>The session you are using now is among these.</p>")
    else:
        parts.append("<p>No signed-in sessions are listed.</p>")
    parts.append(
        '<form method="post" action="/account/sign-out-everywhere">'
        '<button type="submit">Sign out everywhere</button>'
        "</form>"
    )
    parts.append("<h2>Shared by me</h2><p>Nothing here yet.</p>")
    parts.append("<h2>My recent stones</h2><p>Nothing here yet.</p>")
    return html(page("My account", "".join(parts)))


def get_account(ctx):
    if ctx.account is None:
        return redirect("/login")
    if getattr(ctx.account, "must_change", False):
        return redirect("/first-entry")
    return _account_page(ctx)


def post_display_name(ctx):
    if ctx.account is None:
        return redirect("/login")
    display_name = str(_form_get(ctx, "display_name", "")).strip()
    ctx.accounts.update_display_name(ctx.account.id, display_name)
    # Reflect the change on the in-context account when it is a plain object.
    try:
        ctx.account.display_name = display_name
    except Exception:
        pass
    return _account_page(ctx, notice="Display name changed.")


def post_password(ctx):
    if ctx.account is None:
        return redirect("/login")
    current = str(_form_get(ctx, "current_password", ""))
    new = str(_form_get(ctx, "new_password", ""))
    new2 = str(_form_get(ctx, "new_password2", ""))
    if new != new2:
        return _account_page(
            ctx, error="The two new passwords do not match \u2014 "
                       "type them again.")
    try:
        changed = ctx.accounts.change_password(ctx.account.id, current, new)
    except ValueError as exc:
        return _account_page(ctx, error=str(exc))
    if not changed:
        return _account_page(
            ctx, error="Your current password does not match \u2014 "
                       "check the letters and try again.")
    # Revoke every session (the contract has no revoke-others primitive),
    # then cut a fresh session for this device and hand it back as a cookie.
    ctx.sessions.revoke_all(ctx.account.id)
    token = ctx.sessions.create(ctx.account.id,
                                user_agent=getattr(ctx, "user_agent", "") or "",
                                remember=True)
    response = _account_page(
        ctx, notice="Password changed. Other devices have been signed out.")
    return _set_header(response, "Set-Cookie",
                       _session_cookie(token, getattr(ctx, "cfg", None)))


def post_sign_out_everywhere(ctx):
    if ctx.account is None:
        return redirect("/login")
    ctx.sessions.revoke_all(ctx.account.id)
    response = redirect("/login")
    return _set_header(response, "Set-Cookie", _clear_cookie())


# ---------------------------------------------------------------- Register

def _register_page(ctx, notice=None, error=None):
    parts = [_NAV, "<h1>Accounts</h1>"]
    if notice:
        parts.append(f'<p class="notice">{esc(notice)}</p>')
    if error:
        parts.append(f'<p class="error">{esc(error)}</p>')
    parts.append("<h2>People of the hall</h2>")
    people = ctx.accounts.list_people() or []
    rows = []
    for person in people:
        last_seen = person.last_seen_at if getattr(person, "last_seen_at", None) else "Never"
        if getattr(person, "closed", False):
            actions = "Closed"
        else:
            pid = esc(str(person.id))
            actions = (
                '<form method="post" action="/hall/accounts/reset">'
                f'<input type="hidden" name="account_id" value="{pid}">'
                '<label>New password <input name="new_password" '
                'type="password"></label> '
                '<button type="submit">Reset password</button></form>'
                '<form method="post" action="/hall/accounts/close">'
                f'<input type="hidden" name="account_id" value="{pid}">'
                '<button type="submit">Close seat</button></form>'
            )
        rows.append(
            "<tr>"
            f"<td>{esc(person.hall_name)}</td>"
            f"<td>{esc(person.display_name or '')}</td>"
            f"<td>{esc(person.kind or '')}</td>"
            f"<td>{esc(str(last_seen))}</td>"
            f"<td>{actions}</td>"
            "</tr>"
        )
    parts.append(
        "<table><thead><tr><th>Hall-name</th><th>Display name</th>"
        "<th>Kind</th><th>Last seen</th><th>Actions</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>"
    )
    parts.append(
        "<h2>Make a seat for a person</h2>"
        '<form method="post" action="/hall/accounts">'
        '<label for="hall_name">Hall-name</label> '
        '<input id="hall_name" name="hall_name" type="text"><br>'
        '<label for="password">First password</label> '
        '<input id="password" name="password" type="password"><br>'
        '<label><input name="is_warden" type="checkbox"> Warden</label><br>'
        '<button type="submit">Create person</button>'
        "</form>"
        "<p>The first password is handed over in person. "
        "The person changes it at first entry.</p>"
    )
    parts.append(
        "<h2>Agent seats</h2>"
        "<table><thead><tr><th>Agent</th><th>Keeper</th>"
        "<th>Reach</th><th>Powers</th><th>Pass-runes</th>"
        "<th>Last used</th></tr></thead>"
        "<tbody><tr><td colspan=\"6\">No agent seats yet \u2014 "
        "seats are named and kept under \u00a79.3 as the Agent Web "
        "is woven.</td></tr></tbody></table>"
    )
    return html(page("Accounts", "".join(parts)))


def _warden_gate(ctx):
    """None if ctx may use the register, else the Response to return."""
    if ctx.account is None:
        return redirect("/login")
    if not getattr(ctx.account, "is_warden", False):
        return _wardens_only()
    return None


def get_register(ctx):
    gate = _warden_gate(ctx)
    if gate is not None:
        return gate
    return _register_page(ctx)


def post_create_person(ctx):
    gate = _warden_gate(ctx)
    if gate is not None:
        return gate
    hall_name = str(_form_get(ctx, "hall_name", "")).strip()
    password = str(_form_get(ctx, "password", ""))
    is_warden = _checkbox(ctx, "is_warden")
    try:
        ctx.accounts.create_person(hall_name, password,
                                   is_warden=is_warden, must_change=True)
    except DuplicateName as exc:
        return _register_page(ctx, error=str(exc) or "That hall-name is already taken.")
    except ValueError as exc:
        return _register_page(ctx, error=str(exc))
    return _register_page(ctx, notice=f"Seat made for {hall_name}.")


def post_reset_password(ctx):
    gate = _warden_gate(ctx)
    if gate is not None:
        return gate
    account_id = _parse_account_id(ctx)
    if account_id is None:
        return _bad_request("The account id is not a number.")
    target = ctx.accounts.get_by_id(account_id)
    if target is None:
        return _bad_request("No such seat.")
    new_password = str(_form_get(ctx, "new_password", ""))
    try:
        ctx.accounts.set_password(account_id, new_password, must_change=True)
    except ValueError as exc:
        return _register_page(ctx, error=str(exc))
    return _register_page(
        ctx, notice=f"Password reset for {target.hall_name} \u2014 "
                    "it must be changed at first entry.")


def post_close_seat(ctx):
    gate = _warden_gate(ctx)
    if gate is not None:
        return gate
    account_id = _parse_account_id(ctx)
    if account_id is None:
        return _bad_request("The account id is not a number.")
    if account_id == ctx.account.id:
        return _register_page(ctx, error="You cannot close your own seat.")
    target = ctx.accounts.get_by_id(account_id)
    if target is None:
        return _bad_request("No such seat.")
    ctx.accounts.close_account(account_id)
    if ctx.sessions is not None:
        ctx.sessions.revoke_all(account_id)
    return _register_page(ctx, notice=f"Seat closed for {target.hall_name}.")


# ---------------------------------------------------------------- Routes

def routes():
    return [
        ("GET", "/account", get_account),
        ("POST", "/account/display-name", post_display_name),
        ("POST", "/account/password", post_password),
        ("POST", "/account/sign-out-everywhere", post_sign_out_everywhere),
        ("GET", "/hall/accounts", get_register),
        ("POST", "/hall/accounts", post_create_person),
        ("POST", "/hall/accounts/reset", post_reset_password),
        ("POST", "/hall/accounts/close", post_close_seat),
    ]
