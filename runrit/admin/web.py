"""The warden's web hall — DESIGN §9.1/§9.3/§5.5.

A plain WSGI layer (stdlib only) over :class:`WardenService`. Every
surface a warden needs lives here: the register of people and agent
seats at ``/hall/accounts``, the hall settings at ``/hall/settings``,
and the session register at ``/hall/sessions``. A warden does
everything through these pages, never by opening a config file.

The Door (WS-1) hands us the signed-in person through
``session_resolver``; anyone who is not a warden of the hall — or not
signed in at all — is turned away from every room alike.
"""

from __future__ import annotations

import html
from urllib.parse import parse_qs, quote, unquote

try:  # The service and its contracts are the authority for these names.
    from .service import POWERS, AdminError, Reach
except Exception:  # pragma: no cover - service not yet landed
    POWERS = {"read", "carve", "share", "restore"}

    class AdminError(Exception):
        """Fallback so this module still imports beside a young service."""

    class Reach:  # minimal stand-in matching the contract values
        GRANTED_ONLY = "granted-only"
        WHOLE_STORE = "whole-store"

        def __init__(self, value):
            self.value = value

__all__ = ["make_app"]

STYLE = """
body{background:#14101d;color:#ece5d3;font-family:Georgia,serif;margin:2em auto;max-width:62em;padding:0 1em;line-height:1.45}
h1,h2,h3{color:#c9a7ff;font-weight:normal}
a{color:#c9a7ff}
table{border-collapse:collapse;width:100%;margin:1em 0}
th,td{border:1px solid #3a2f52;padding:.4em .6em;text-align:left;vertical-align:top}
th{color:#c9a7ff}
fieldset{border:1px solid #3a2f52;margin:1em 0}
legend{color:#c9a7ff;padding:0 .4em}
label{display:block;margin:.5em 0 .2em}
input,select{background:#1d1730;color:#ece5d3;border:1px solid #3a2f52;padding:.3em}
button{background:#3a2f52;color:#ece5d3;border:1px solid #c9a7ff;padding:.35em .9em;cursor:pointer}
.notice{border:1px solid #c9a7ff;background:#241b3a;padding:.6em .9em}
.error{border:1px solid #e08a8a;background:#3a1b22;padding:.6em .9em}
.small{font-size:.85em;color:#bdb2cf}
code{background:#1d1730;padding:.2em .4em}
nav a{margin-right:1em}
"""

REACH_WORDS = {
    "granted-only": "Only files granted to it",
    "whole-store": "The whole Store",
}

POWER_WORDS = {
    "read": "Read — open and read files",
    "carve": "Carve — write and change files",
    "share": "Share — make shares of files",
    "restore": "Restore — bring files back from the trash",
}


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def when(value, never="not yet") -> str:
    """A moment in plain words; a missing moment says so honestly."""
    if value is None:
        return never
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)


def reach_value(reach) -> str:
    return str(getattr(reach, "value", reach))


def reach_words(reach) -> str:
    return REACH_WORDS.get(reach_value(reach), reach_value(reach))


def to_reach(raw):
    """Turn a form value into the service's Reach, if it has one."""
    try:
        return Reach(raw)
    except Exception:
        return raw


def power_words(powers) -> str:
    if not powers:
        return "no powers"
    return ", ".join(POWER_WORDS.get(p, p).split(" — ")[0] for p in sorted(powers))


def kind_words(kind) -> str:
    value = str(getattr(kind, "value", kind)).lower()
    return {"person": "Person", "agent": "Agent seat"}.get(value, value)


def deed_text(deed) -> str:
    """One ledger deed in words, whatever shape the ledger keeps."""
    if isinstance(deed, str):
        return deed
    if isinstance(deed, dict):
        parts = [str(v) for v in deed.values() if v is not None]
        return " — ".join(parts)
    words = []
    for attr in ("what", "action", "deed", "summary", "text"):
        value = getattr(deed, attr, None)
        if value:
            words.append(str(value))
            break
    for attr in ("at", "when", "created_at"):
        value = getattr(deed, attr, None)
        if value:
            words.append(when(value))
            break
    return " — ".join(words) if words else str(deed)


def page(title, body, notice=None, error=None):
    banners = ""
    if notice:
        banners += f'<p class="notice">{esc(notice)}</p>'
    if error:
        banners += f'<p class="error">{esc(error)}</p>'
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{esc(title)}</title><style>{STYLE}</style></head><body>"
        "<nav><a href='/hall/accounts'>The register</a>"
        "<a href='/hall/settings'>Hall settings</a>"
        "<a href='/hall/sessions'>Sessions</a></nav>"
        f"<h1>{esc(title)}</h1>{banners}{body}</body></html>"
    )


# ---------------------------------------------------------------- the register

def _person_row(person):
    kind = "Warden" if person.is_warden else "Person of the hall"
    if person.must_change_password:
        kind += " — password to be changed at first entry"
    state = "Closed" if person.closed else "Open"
    deeds = ""
    if not person.closed:
        base = "/hall/accounts/people/" + quote(person.hall_name, safe="")
        deeds = (
            f"<form method='post' action='{base}/reset'>"
            "<label>New password "
            "<input type='password' name='new_password' required></label>"
            "<button type='submit'>Reset password</button></form>"
            f"<form method='post' action='{base}/close'>"
            "<p>Closing shuts this person out of the hall; "
            "their files stay in the Store.</p>"
            "<button type='submit'>Close this person</button></form>"
        )
    return (
        "<tr>"
        f"<td>{esc(person.hall_name)}</td>"
        f"<td>{esc(person.display_name)}</td>"
        f"<td>{esc(kind)}</td>"
        f"<td>{esc(when(person.last_seen_at))}</td>"
        f"<td>{esc(state)}</td>"
        f"<td>{deeds}</td>"
        "</tr>"
    )


def _found_person_form():
    return (
        "<form method='post' action='/hall/accounts/people'><fieldset>"
        "<legend>Found a person</legend>"
        "<label>Hall name <input type='text' name='hall_name' required></label>"
        "<label>Display name <input type='text' name='display_name' required></label>"
        "<label>First password "
        "<input type='password' name='first_password' required></label>"
        "<label><input type='checkbox' name='is_warden' value='yes'> "
        "This person is a warden of the hall</label>"
        "<p>The first password is handed over in person, and the one who "
        "receives it changes it at first entry.</p>"
        "<button type='submit'>Found this person</button>"
        "</fieldset></form>"
    )


def _reach_select(current=None):
    options = ""
    for value in ("granted-only", "whole-store"):
        chosen = " selected" if current == value else ""
        options += f"<option value='{value}'{chosen}>{esc(REACH_WORDS[value])}</option>"
    return f"<select name='reach'>{options}</select>"


def _power_boxes(current=()):
    boxes = ""
    for power in sorted(POWERS):
        checked = " checked" if power in current else ""
        boxes += (
            f"<label><input type='checkbox' name='powers' "
            f"value='{esc(power)}'{checked}> {esc(POWER_WORDS.get(power, power))}</label>"
        )
    return boxes


def _seat_row(seat):
    state = "Closed" if seat.closed else "Open"
    return (
        "<tr>"
        f"<td>{esc(seat.seat_name)}</td>"
        f"<td>{esc(seat.keeper)}</td>"
        f"<td>{esc(reach_words(seat.reach))}</td>"
        f"<td>{esc(power_words(seat.powers))}</td>"
        f"<td>{esc(state)}</td>"
        "</tr>"
    )


def _rune_line(rune):
    if getattr(rune, "revoked_at", None):
        state = "Revoked"
    elif getattr(rune, "active", True):
        state = "Active"
    else:
        state = "Revoked"
    line = (
        f"<li>Pass-rune <code>{esc(rune.prefix)}…</code> — born "
        f"{esc(when(rune.created_at))}, last used "
        f"{esc(when(rune.last_used_at))}, {esc(state.lower())}."
    )
    if state == "Active":
        action = (
            "/hall/accounts/seats/" + quote(rune.seat_name, safe="")
            + "/runes/" + quote(str(rune.rune_id), safe="") + "/revoke"
        )
        line += (
            f" <form method='post' action='{action}'>"
            "<button type='submit'>Revoke this rune</button></form>"
        )
    return line + "</li>"


def _seat_section(service, actor, seat, runes):
    if seat.closed:
        return ""
    base = "/hall/accounts/seats/" + quote(seat.seat_name, safe="")
    own_runes = [r for r in runes if r.seat_name == seat.seat_name]
    own_runes += [r for r in (getattr(seat, "runes", None) or []) if r not in own_runes]
    rune_html = ""
    if own_runes:
        rune_html = "<h4>Its pass-runes</h4><ul>" + "".join(_rune_line(r) for r in own_runes) + "</ul>"
    try:
        deeds = service.seat_ledger(actor, seat.seat_name) or []
    except Exception:
        deeds = []
    ledger_html = ""
    if deeds:
        items = "".join(f"<li>{esc(deed_text(d))}</li>" for d in deeds)
        ledger_html = f"<h4>Recent deeds</h4><ul class='small'>{items}</ul>"
    return (
        f"<section><h3>The seat {esc(seat.seat_name)}</h3>"
        f"<form method='post' action='{base}/scope'><fieldset>"
        "<legend>Set its scope</legend>"
        f"<label>Reach {_reach_select(reach_value(seat.reach))}</label>"
        f"<fieldset><legend>Powers</legend>{_power_boxes(seat.powers)}</fieldset>"
        "<button type='submit'>Set scope</button></fieldset></form>"
        f"<form method='post' action='{base}/runes'><fieldset>"
        "<legend>Cut a pass-rune</legend>"
        "<p>A pass-rune lets the seat's keeper-programme speak for the seat. "
        "The secret is shown once, when it is cut.</p>"
        "<button type='submit'>Cut a pass-rune</button></fieldset></form>"
        f"<form method='post' action='{base}/close'><fieldset>"
        "<legend>Close this seat</legend>"
        "<p>Closing a seat revokes its runes and ends its sessions "
        "in the same act.</p>"
        "<button type='submit'>Close this seat</button></fieldset></form>"
        f"{rune_html}{ledger_html}</section>"
    )


def _found_seat_form():
    return (
        "<form method='post' action='/hall/accounts/seats'><fieldset>"
        "<legend>Found an agent seat</legend>"
        "<label>Seat name <input type='text' name='seat_name' required></label>"
        "<label>Keeper <input type='text' name='keeper' required></label>"
        f"<label>Reach {_reach_select()}</label>"
        f"<fieldset><legend>Powers</legend>{_power_boxes()}</fieldset>"
        "<button type='submit'>Found this seat</button>"
        "</fieldset></form>"
    )


def accounts_page(service, actor, notice=None, error=None):
    register = service.register(actor)
    people = register.get("people", [])
    seats = register.get("seats", [])
    runes = register.get("runes", []) or []
    if not runes and hasattr(service, "seat_runes"):
        for s in seats:
            runes += service.seat_runes(actor, s.seat_name)
    people_rows = "".join(_person_row(p) for p in people)
    seat_rows = "".join(_seat_row(s) for s in seats)
    sections = "".join(_seat_section(service, actor, s, runes) for s in seats)
    body = (
        "<h2>People of the hall</h2>"
        "<table><thead><tr><th>Hall name</th><th>Display name</th>"
        "<th>Kind</th><th>Last seen</th><th>State</th><th>Deeds</th>"
        f"</tr></thead><tbody>{people_rows}</tbody></table>"
        f"{_found_person_form()}"
        "<h2>Agent seats</h2>"
        "<table><thead><tr><th>Seat name</th><th>Keeper</th><th>Reach</th>"
        "<th>Powers</th><th>State</th></tr></thead>"
        f"<tbody>{seat_rows}</tbody></table>"
        f"{_found_seat_form()}{sections}"
    )
    return page("The register of the hall", body, notice, error)


# ------------------------------------------------------- settings and sessions

def settings_page(service, actor, notice=None, error=None):
    settings = service.get_settings(actor)
    policy = str(getattr(settings.link_share_policy, "value", settings.link_share_policy))
    allowed = " selected" if policy == "allowed" else ""
    wardens = " selected" if policy == "wardens-only" else ""
    body = (
        "<form method='post' action='/hall/settings'><fieldset>"
        "<legend>Hall settings</legend>"
        "<label>Store display name (display only — it names the Store "
        "on the hall's pages and changes nothing else) "
        f"<input type='text' name='store_display_name' "
        f"value='{esc(settings.store_display_name)}'></label>"
        "<label>Link shares <select name='link_share_policy'>"
        f"<option value='allowed'{allowed}>Anyone of the hall may make link shares</option>"
        f"<option value='wardens-only'{wardens}>Only wardens may make link shares</option>"
        "</select></label>"
        "<label>Trash span, in days "
        f"<input type='number' name='trash_span_days' min='0' "
        f"value='{esc(settings.trash_span_days)}'></label>"
        "<button type='submit'>Keep these settings</button>"
        "</fieldset></form>"
        "<p>Where the hall listens and where the Store lives are set in "
        "the service's own config on the Pi — they cannot be changed "
        "from this page, by design.</p>"
    )
    return page("Hall settings", body, notice, error)


def sessions_page(service, actor, notice=None, error=None):
    sessions = service.list_sessions(actor)
    rows = ""
    subjects = []
    for record in sessions:
        state = "Revoked" if record.revoked else "Live"
        deeds = ""
        if not record.revoked:
            action = "/hall/sessions/" + quote(str(record.session_id), safe="") + "/revoke"
            deeds = (
                f"<form method='post' action='{action}'>"
                "<button type='submit'>Revoke this session</button></form>"
            )
        if record.subject not in subjects:
            subjects.append(record.subject)
        rows += (
            "<tr>"
            f"<td>{esc(record.subject)}</td>"
            f"<td>{esc(kind_words(record.kind))}</td>"
            f"<td>{esc(record.device_words)}</td>"
            f"<td>{esc(when(record.started_at))}</td>"
            f"<td>{esc(when(record.last_seen_at))}</td>"
            f"<td>{esc(state)}</td>"
            f"<td>{deeds}</td>"
            "</tr>"
        )
    sign_outs = "".join(
        "<form method='post' action='/hall/sessions/sign-out-everywhere'>"
        f"<input type='hidden' name='subject' value='{esc(subject)}'>"
        f"<button type='submit'>Sign out {esc(subject)} everywhere</button></form>"
        for subject in subjects
    )
    body = (
        "<table><thead><tr><th>Subject</th><th>Kind</th><th>Device</th>"
        "<th>Started</th><th>Last seen</th><th>State</th><th>Deeds</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>{sign_outs}"
    )
    return page("The session register", body, notice, error)


def secret_once_page(seat_name, secret):
    body = (
        f"<p>A pass-rune is cut for the seat {esc(seat_name)}. "
        "Give its secret to the seat's keeper now:</p>"
        f"<p><code>{esc(secret)}</code></p>"
        "<label>The pass-rune secret "
        f"<input type='text' readonly value='{esc(secret)}'></label>"
        "<p><strong>This is shown once. If it is lost, cut a new one "
        "and revoke the old.</strong></p>"
        "<p><a href='/hall/accounts'>Back to the register</a></p>"
    )
    return page("A pass-rune is cut", body)


def forbidden_page():
    body = (
        "<p>This room is kept by the wardens of the hall, and only a "
        "warden may enter it. If you are a warden, sign in at the door "
        "of the hall and come back this way. If you are not, there is "
        "nothing here for you — the hall keeps its own counsel.</p>"
    )
    return page("Kept by the wardens", body)


def missing_page():
    body = (
        "<p>There is no such room in this hall. The corridor you "
        "followed leads nowhere.</p>"
        "<p><a href='/hall/accounts'>Go to the register of the hall</a></p>"
    )
    return page("No such room", body)


# ------------------------------------------------------------------- the app

def _form(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        length = 0
    raw = environ["wsgi.input"].read(length) if length else b""
    return parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True)


def _first(form, name, default=""):
    values = form.get(name)
    return values[0] if values else default


def make_app(service, session_resolver):
    """Build the warden's WSGI app over a WardenService.

    ``session_resolver(environ)`` is the WS-1 Door seam: it returns the
    signed-in Person, or None. Only an open warden passes.
    """

    def respond(start_response, status, body_text):
        data = body_text.encode("utf-8")
        start_response(status, [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(data))),
        ])
        return [data]

    def app(environ, start_response):
        try:
            person = session_resolver(environ)
        except Exception:
            person = None
        if person is None or getattr(person, "closed", False) or not getattr(person, "is_warden", False):
            return respond(start_response, "403 Forbidden", forbidden_page())
        actor = person.hall_name
        method = environ.get("REQUEST_METHOD", "GET").upper()
        parts = [unquote(p) for p in environ.get("PATH_INFO", "/").split("/") if p != ""]

        def accounts(notice=None, error=None, status="200 OK"):
            return respond(start_response, status, accounts_page(service, actor, notice, error))

        def settings(notice=None, error=None, status="200 OK"):
            return respond(start_response, status, settings_page(service, actor, notice, error))

        def sessions(notice=None, error=None, status="200 OK"):
            return respond(start_response, status, sessions_page(service, actor, notice, error))

        try:
            if method == "GET" and parts == ["hall", "accounts"]:
                return accounts()
            if method == "GET" and parts == ["hall", "settings"]:
                return settings()
            if method == "GET" and parts == ["hall", "sessions"]:
                return sessions()
            if method == "POST":
                form = _form(environ)
                if parts == ["hall", "accounts", "people"]:
                    display = _first(form, "display_name")
                    service.found_person(
                        actor, _first(form, "hall_name"), display,
                        _first(form, "first_password"),
                        is_warden=bool(form.get("is_warden")),
                    )
                    return accounts(notice=f"Founded — {display or _first(form, 'hall_name')} is of the hall now.")
                if len(parts) == 5 and parts[:3] == ["hall", "accounts", "people"] and parts[4] == "reset":
                    service.reset_person_password(actor, parts[3], _first(form, "new_password"))
                    return accounts(notice=f"The password for {parts[3]} is reset; it will be changed at their next entry.")
                if len(parts) == 5 and parts[:3] == ["hall", "accounts", "people"] and parts[4] == "close":
                    service.close_person(actor, parts[3])
                    return accounts(notice=f"{parts[3]} is closed to the hall now.")
                if parts == ["hall", "accounts", "seats"]:
                    powers = form.get("powers") or []
                    service.found_seat(
                        actor, _first(form, "seat_name"), _first(form, "keeper"),
                        reach=to_reach(_first(form, "reach", "granted-only")),
                        powers=set(powers) if powers else None,
                    )
                    return accounts(notice=f"Founded — the seat {_first(form, 'seat_name')} stands in the hall now.")
                if len(parts) == 5 and parts[:3] == ["hall", "accounts", "seats"] and parts[4] == "scope":
                    service.set_seat_scope(
                        actor, parts[3],
                        reach=to_reach(_first(form, "reach", "granted-only")),
                        powers=set(form.get("powers") or []),
                    )
                    return accounts(notice=f"The scope of the seat {parts[3]} is set.")
                if len(parts) == 5 and parts[:3] == ["hall", "accounts", "seats"] and parts[4] == "runes":
                    _rune, secret = service.cut_pass_rune(actor, parts[3])
                    return respond(start_response, "200 OK", secret_once_page(parts[3], secret))
                if len(parts) == 7 and parts[:3] == ["hall", "accounts", "seats"] and parts[4] == "runes" and parts[6] == "revoke":
                    service.revoke_pass_rune(actor, parts[5])
                    return accounts(notice="The pass-rune is revoked; it speaks no more.")
                if len(parts) == 5 and parts[:3] == ["hall", "accounts", "seats"] and parts[4] == "close":
                    service.close_seat(actor, parts[3])
                    return accounts(notice=f"The seat {parts[3]} is closed; its runes are revoked and its sessions ended.")
                if parts == ["hall", "settings"]:
                    try:
                        span = int(_first(form, "trash_span_days"))
                    except ValueError:
                        return settings(error="The trash span must be a whole number of days.", status="400 Bad Request")
                    service.update_settings(
                        actor,
                        store_display_name=_first(form, "store_display_name"),
                        link_share_policy=_first(form, "link_share_policy"),
                        trash_span_days=span,
                    )
                    return settings(notice="The hall settings are kept.")
                if len(parts) == 4 and parts[:2] == ["hall", "sessions"] and parts[3] == "revoke":
                    service.revoke_session(actor, parts[2])
                    return sessions(notice="That session is ended.")
                if parts == ["hall", "sessions", "sign-out-everywhere"]:
                    subject = _first(form, "subject")
                    service.sign_out_everywhere(actor, subject)
                    return sessions(notice=f"{subject} is signed out everywhere.")
        except AdminError as exc:
            message = str(exc) or "The hall could not do that."
            if parts[:2] == ["hall", "settings"]:
                return settings(error=message, status="400 Bad Request")
            if parts[:2] == ["hall", "sessions"]:
                return sessions(error=message, status="400 Bad Request")
            return accounts(error=message, status="400 Bad Request")
        return respond(start_response, "404 Not Found", missing_page())

    return app
