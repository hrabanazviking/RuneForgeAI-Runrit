"""The token door: the HTTP surface of the agent web (DESIGN 10.1).

Stdlib only (http.server). This server serves ONLY the agent web:
there is no human web here - /, /login, /file/... all answer the
fixed 404 error shape pointing at /agent/manifest.

Authentication (every door except GET /agent/manifest): the header
``Authorization: Bearer <pass-rune>``. The rune is verified through
RuneRegistry.verify -> seat_id, then the seat is loaded through
SeatRegistry.get_seat. A verified rune whose seat is missing answers
rune_unknown. A closed seat is refused by ops; the door passes
through.

Every authenticated response carries X-Runrit-Seat and
X-Runrit-Budget-Remaining headers. The budget is counted via
SeatRegistry.note_budget_use(seat_id, today_utc) exactly once per
authenticated request (session included; the unauthenticated
manifest excluded); None (unlimited) is shown as "unlimited".

Host and port are arguments to make_server (config on the machine),
never literals in this module.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import errors
from .manifest import get_manifest


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _not_found(path: str) -> errors.AgentError:
    return errors.AgentError(
        "not_found",
        f"No door at {path} on the agent web.",
        "The manifest at /agent/manifest describes every door on "
        "this surface.",
        http_status=404)


def _bearer_error(what: str) -> errors.AgentError:
    err = errors.bad_request(
        f"{what}: send the header 'Authorization: Bearer "
        f"<pass-rune>' with a pass-rune cut for your seat")
    # The remedy must name the Bearer shape too (the task's door law).
    err.remedy = ("Send 'Authorization: Bearer <pass-rune>'; the "
                  "manifest at /agent/manifest describes the shape.")
    return err


def make_server(host, port, agent_web, seats=None, runes=None,
                access_log=None):
    """Build (but do not start) the token door's HTTP server.

    host/port come from the caller (config). agent_web is an
    AgentWeb; seats/runes default to the registries the AgentWeb
    itself holds. access_log, when given, is a callable receiving
    (method, path, status, seat_id | None) for every request.
    """
    if seats is None:
        seats = agent_web.seats
    if runes is None:
        runes = agent_web.runes
    ledger = getattr(agent_web, "ledger", None)

    class Handler(BaseHTTPRequestHandler):
        server_version = "RunritAgentWeb/1"

        def log_message(self, format, *args):  # silence default logging
            pass

        # -- plumbing ---------------------------------------------
        def _log(self, status, seat_id):
            if access_log is not None:
                try:
                    access_log(self.command, urlparse(self.path).path,
                               status, seat_id)
                except Exception:
                    pass

        def _send_json(self, status, obj, seat_id=None, remaining=None):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if seat_id is not None:
                self.send_header("X-Runrit-Seat", seat_id)
                self.send_header("X-Runrit-Budget-Remaining",
                                 "unlimited" if remaining is None
                                 else str(remaining))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            self._log(status, seat_id)

        def _send_error(self, err, seat_id=None, remaining=None):
            self._send_json(err.http_status, err.to_dict(),
                            seat_id=seat_id, remaining=remaining)

        def _send_copy(self, entry, content, seat_id, remaining):
            ctype = ("text/markdown" if entry.kind == "md"
                     else "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(content)))
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{entry.name}\"; "
                f"filename*=UTF-8''{quote(entry.name)}")
            self.send_header("X-Runrit-Seat", seat_id)
            self.send_header("X-Runrit-Budget-Remaining",
                             "unlimited" if remaining is None
                             else str(remaining))
            self.end_headers()
            self.wfile.write(content)
            self._log(200, seat_id)

        def _read_json_body(self):
            length = self.headers.get("Content-Length")
            if length is None:
                return {}
            try:
                n = int(length)
            except ValueError:
                raise errors.bad_request("Content-Length is not a number")
            raw = self.rfile.read(n) if n > 0 else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise errors.bad_request("the body is not valid JSON")
            if not isinstance(data, dict):
                raise errors.bad_request("the body must be a JSON object")
            return data

        def _authenticate(self):
            """Return (seat, remaining). Raises AgentError."""
            header = self.headers.get("Authorization")
            if header is None:
                raise _bearer_error("the Authorization header is missing")
            parts = header.split()
            if len(parts) != 2 or parts[0] != "Bearer" or not parts[1]:
                raise _bearer_error("the Authorization header is ill-formed")
            seat_id = runes.verify(parts[1], _now_iso())
            seat = seats.get_seat(seat_id)
            if seat is None:
                raise errors.rune_unknown()
            remaining = seats.note_budget_use(seat_id, _today_utc())
            return seat, remaining

        # -- routing ------------------------------------------------
        def _dispatch(self):
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            segments = [unquote(s) for s in path.split("/") if s != ""]
            method = self.command

            # The one unauthenticated door.
            if segments == ["agent", "manifest"]:
                if method != "GET":
                    self._send_error(_not_found(path))
                    return
                self._send_json(200, get_manifest())
                return

            # Recognise the known door shapes (any method), so a
            # wrong method on a known path is the same 404 shape.
            route = None
            file_id = None
            if segments == ["agent", "session"]:
                route = ("POST", "session")
            elif segments == ["agent", "files"]:
                route = ("GET", "list_files")
            elif segments == ["agent", "ledger"]:
                route = ("GET", "ledger")
            elif len(segments) == 3 and segments[:2] == ["agent", "files"]:
                route, file_id = ("GET", "read_file"), segments[2]
            elif len(segments) == 4 and segments[:2] == ["agent", "files"]:
                file_id = segments[2]
                sub = segments[3]
                route = {"stones": ("GET", "list_stones"),
                         "carve": ("POST", "carve"),
                         "restore": ("POST", "restore"),
                         "share": ("POST", "share"),
                         "revoke-share": ("POST", "revoke_share"),
                         "copy": ("GET", "copy")}.get(sub)
            if route is None or route[0] != method:
                self._send_error(_not_found(path))
                return
            name = route[1]

            seat = None
            remaining = None
            try:
                seat, remaining = self._authenticate()
                if name == "session":
                    self._send_json(200, agent_web.session(seat),
                                    seat.seat_id, remaining)
                elif name == "list_files":
                    page = query.get("page", ["1"])[0]
                    page_size = query.get("page_size", ["50"])[0]
                    try:
                        page = int(page)
                    except (TypeError, ValueError):
                        pass
                    try:
                        page_size = int(page_size)
                    except (TypeError, ValueError):
                        pass
                    self._send_json(200, agent_web.list_files(
                        seat, page=page, page_size=page_size),
                        seat.seat_id, remaining)
                elif name == "read_file":
                    stone = query.get("stone", [None])[0]
                    if stone:
                        result = agent_web.read_stone(seat, file_id, stone)
                    else:
                        result = agent_web.read_file(seat, file_id)
                    self._send_json(200, result, seat.seat_id, remaining)
                elif name == "list_stones":
                    self._send_json(200, agent_web.list_stones(seat, file_id),
                                    seat.seat_id, remaining)
                elif name == "carve":
                    body = self._read_json_body()
                    content = body.get("content")
                    if not isinstance(content, str):
                        raise errors.bad_request(
                            "a carving body must carry 'content' as "
                            "utf-8 text")
                    result = agent_web.carve(
                        seat, file_id, content.encode("utf-8"),
                        base_stone=body.get("base_stone"),
                        unconditional=bool(body.get("unconditional", False)))
                    self._send_json(200, result, seat.seat_id, remaining)
                elif name == "restore":
                    body = self._read_json_body()
                    stone = body.get("stone")
                    if not stone:
                        raise errors.bad_request(
                            "a restore body must carry 'stone' naming "
                            "the stone to restore")
                    self._send_json(200, agent_web.restore_stone(
                        seat, file_id, stone), seat.seat_id, remaining)
                elif name == "share":
                    body = self._read_json_body()
                    for field_name in ("holder_id", "holder_kind", "role"):
                        if not body.get(field_name):
                            raise errors.bad_request(
                                f"a share body must carry '{field_name}'")
                    self._send_json(200, agent_web.share(
                        seat, file_id, body["holder_id"],
                        body["holder_kind"], body["role"]),
                        seat.seat_id, remaining)
                elif name == "revoke_share":
                    body = self._read_json_body()
                    if not body.get("holder_id"):
                        raise errors.bad_request(
                            "a revoke-share body must carry 'holder_id'")
                    self._send_json(200, agent_web.revoke_share(
                        seat, file_id, body["holder_id"]),
                        seat.seat_id, remaining)
                elif name == "copy":
                    entry, _stone, content = agent_web.take_copy(seat, file_id)
                    self._send_copy(entry, content, seat.seat_id, remaining)
                elif name == "ledger":
                    limit_raw = query.get("limit", ["50"])[0]
                    try:
                        limit = int(limit_raw)
                    except (TypeError, ValueError):
                        raise errors.bad_request("limit must be a number")
                    deeds = (ledger.recent(seat.seat_id, limit=limit)
                             if ledger is not None else [])
                    self._send_json(200, {"seat_id": seat.seat_id,
                                          "deeds": deeds, "recent": deeds},
                                    seat.seat_id, remaining)
            except errors.AgentError as err:
                if seat is not None:
                    self._send_error(err, seat.seat_id, remaining)
                else:
                    self._send_error(err)
            except Exception as exc:  # never leak a bare stack to the wire
                err = errors.AgentError("internal_error", str(exc),
                                        None, http_status=500)
                if seat is not None:
                    self._send_error(err, seat.seat_id, remaining)
                else:
                    self._send_error(err)

        do_GET = _dispatch
        do_POST = _dispatch
        do_PUT = _dispatch
        do_DELETE = _dispatch
        do_PATCH = _dispatch
        do_HEAD = _dispatch
        do_OPTIONS = _dispatch

    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    import os
    import sys

    from .fixture_store import FixtureStore
    from .ledger import DeedLedger
    from .ops import AgentWeb
    from .runes import RuneRegistry
    from .seats import SeatRegistry

    _host = os.environ.get("RUNRIT_AGENT_HOST") or (sys.argv[1] if len(sys.argv) > 1 else None)
    _port = os.environ.get("RUNRIT_AGENT_PORT") or (sys.argv[2] if len(sys.argv) > 2 else None)
    if _host is None or _port is None:
        sys.exit("usage: server host/port come from argv or "
                 "RUNRIT_AGENT_HOST / RUNRIT_AGENT_PORT")
    _store = FixtureStore()
    _seats = SeatRegistry()
    _web = AgentWeb(_store, _seats, RuneRegistry(), DeedLedger())
    make_server(_host, int(_port), _web, _seats, _web.runes).serve_forever()
