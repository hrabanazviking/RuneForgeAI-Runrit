import os
import sys
from http import cookies as http_cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from runrit.web import RequestContext, Response


def _compile(pattern):
    """Compile a route pattern: '/file/{id}/raw' or '/web/{path:path}'."""
    parts = [seg for seg in pattern.split("/") if seg != ""]
    return parts


def _match(parts, path):
    segs = [seg for seg in path.split("/") if seg != ""]
    params = {}
    i = 0
    for part in parts:
        if part.startswith("{") and part.endswith(":path}"):
            params[part[1:-6]] = "/".join(segs[i:])
            return params
        if i >= len(segs):
            return None
        if part.startswith("{") and part.endswith("}"):
            params[part[1:-1]] = segs[i]
        elif part != segs[i]:
            return None
        i += 1
    if i != len(segs):
        return None
    return params


def _wsgi_environ(method, path, query, headers, body, cfg):
    """Build a WSGI environ from the unified handler's request."""
    import io as _io
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "SERVER_NAME": str(cfg.host),
        "SERVER_PORT": str(cfg.port),
        "wsgi.input": _io.BytesIO(body or b""),
        "wsgi.errors": sys.stderr,
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.multithread": True,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    for name, value in headers.items():
        key = name.upper().replace("-", "_")
        if key in ("CONTENT_TYPE", "CONTENT_LENGTH"):
            environ[key] = value
        else:
            environ["HTTP_" + key] = value
    if "CONTENT_LENGTH" not in environ and body:
        environ["CONTENT_LENGTH"] = str(len(body))
    return environ


def _run_wsgi(handler, app, method, path, query, body, cfg):
    """Run a WSGI app in-process and write its answer to the handler."""
    environ = _wsgi_environ(method, path, query, handler.headers, body, cfg)
    captured = {}
    def start_response(status, headers, exc_info=None):
        captured["status"] = status
        captured["headers"] = headers
    chunks = app(environ, start_response)
    try:
        payload = b"".join(
            c if isinstance(c, bytes) else c.encode("utf-8") for c in chunks)
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()
    status_code = int(str(captured.get("status", "200 OK")).split(" ", 1)[0])
    handler.send_response(status_code)
    for k, v in captured.get("headers", []):
        if k.lower() == "content-length":
            continue
        handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    if method != "HEAD":
        handler.wfile.write(payload)


def _proxy_agent(handler, agent_port, method, raw_path, body):
    """Forward /agent/* to the agent web's own server, in-process.

    The agent web (WS-9) is its own HTTP surface with its own handler;
    the unified process hosts it on an internal ephemeral port and
    proxies the public /agent/* paths to it, so the hall answers on
    ONE configured port while the agent door keeps its own discipline
    (token auth, budget headers, access log all live in its handler).
    """
    import http.client
    conn = http.client.HTTPConnection("localhost", agent_port, timeout=30)
    headers = {}
    for name, value in handler.headers.items():
        if name.lower() in ("host", "content-length", "connection"):
            continue
        headers[name] = value
    try:
        conn.request(method, raw_path, body=body if body else None,
                     headers=headers)
        resp = conn.getresponse()
        payload = resp.read()
        status = resp.status
        out_headers = [(k, v) for (k, v) in resp.getheaders()
                       if k.lower() not in ("content-length", "connection",
                                            "transfer-encoding")]
    except Exception:
        handler.send_response(502)
        payload = b'{"code": "agent_door_unreachable", "message": "the agent door did not answer"}'
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)
        return
    finally:
        conn.close()
    handler.send_response(status)
    for k, v in out_headers:
        handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    if method != "HEAD":
        handler.wfile.write(payload)


def build_server(cfg, host=None, port=None):
    from runrit.accounts import AccountStore
    from runrit.sessions import SessionStore
    from runrit.store import Store
    from runrit.stones import StoneStore
    from runrit import door
    db_path = cfg.data_root / "accounts.db"
    accounts = AccountStore(db_path)
    sessions = SessionStore(db_path, session_days=cfg.session_days)
    for store in (accounts, sessions):
        init = getattr(store, "init_schema", None)
        if callable(init):
            init()
    store = Store(str(cfg.data_root))
    stones = StoneStore(store)
    # --- Final-integration wiring (WS-3 Hall, WS-10 warden web, WS-9
    # agent web) over the SAME stores, in the SAME process. ---------
    from runrit.hall.real_store import RealStore as HallRealStore, ws1_to_hall
    from runrit.hall.app import make_app as make_hall_app
    hall_store = HallRealStore(str(cfg.data_root), store=store)
    def _session_account(cookie_header):
        if not cookie_header:
            return None
        jar = http_cookies.SimpleCookie()
        try:
            jar.load(cookie_header)
        except Exception:
            return None
        morsel = jar.get("runrit_session")
        if morsel is None:
            return None
        sess = sessions.validate(morsel.value)
        if sess is None:
            return None
        aid = getattr(sess, "account_id", None)
        return accounts.get_by_id(aid) if aid is not None else None
    def hall_resolver(environ):
        acct = _session_account(environ.get("HTTP_COOKIE"))
        return ws1_to_hall(acct) if acct is not None else None
    hall_app = make_hall_app(hall_store, hall_resolver)
    from runrit.admin.real_store import RealStore as AdminRealStore
    from runrit.admin.service import WardenService
    from runrit.admin.web import make_app as make_admin_app
    admin_store = AdminRealStore(str(db_path))
    warden_service = WardenService(admin_store)
    def admin_resolver(environ):
        return _session_account(environ.get("HTTP_COOKIE"))
    admin_app = make_admin_app(warden_service, admin_resolver)
    from runrit.agentweb.real_store import RealStore as AgentRealStore
    from runrit.agentweb.seats import SeatRegistry
    from runrit.agentweb.runes import RuneRegistry
    from runrit.agentweb.ledger import DeedLedger
    from runrit.agentweb.ops import AgentWeb
    from runrit.agentweb.server import make_server as make_agent_server
    import threading as _threading
    agent_store = AgentRealStore(str(cfg.data_root), file_store=store)
    # The agent door must read the SAME registry instances the warden
    # web writes (both registries cache in memory; two instances over
    # one file diverge — a seat founded or a rune cut on the human web
    # would be unknown to the agent door). AdminRealStore already
    # holds SeatRegistry/RuneRegistry over the same paths.
    agent_seats = admin_store.seats
    agent_runes = admin_store.runes
    agent_ledger = DeedLedger(path=str(cfg.data_root / ".runrit" / "agent-ledger.jsonl"))
    agent_web = AgentWeb(agent_store, agent_seats, agent_runes, agent_ledger)
    agent_server = make_agent_server("localhost", 0, agent_web,
                                     agent_seats, agent_runes)
    agent_port = agent_server.server_address[1]
    _threading.Thread(target=agent_server.serve_forever, daemon=True,
                      name="runrit-agentweb").start()
    route_table = list(door.routes())
    try:
        from runrit import account as account_mod
        route_table += list(account_mod.routes())
    except ImportError:
        pass
    try:
        from runrit import files_web
        route_table += list(files_web.routes())
    except ImportError:
        pass
    compiled = [(m, _compile(p), h) for (m, p, h) in route_table]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass
        def _dispatch(self, method):
            raw_path = self.path
            path = self.path.split("?", 1)[0]
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            form = {}
            raw_body = b""
            if method in ("POST", "PUT", "PATCH"):
                length = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(length) if length else b""
                raw = raw_body.decode("utf-8", "replace")
                parsed = parse_qs(raw)
                form = {k: v[0] if v else "" for k, v in parsed.items()}
            cookie_dict = {}
            ch = self.headers.get("Cookie")
            if ch:
                jar = http_cookies.SimpleCookie()
                try:
                    jar.load(ch)
                    cookie_dict = {k: m.value for k, m in jar.items()}
                except Exception:
                    cookie_dict = {}
            token = cookie_dict.get("runrit_session")
            account = None
            if token:
                sess = sessions.validate(token)
                if sess is not None:
                    aid = getattr(sess, "account_id", None)
                    if aid is not None:
                        account = accounts.get_by_id(aid)
            if path == "/agent" or path.startswith("/agent/"):
                _proxy_agent(self, agent_port, method, raw_path, raw_body)
                return
            # The warden web (WS-10) owns the /hall/* surfaces — with
            # one carve-out: WS-1's register POSTs (POST /hall/accounts
            # create-person, /hall/accounts/reset, /hall/accounts/close)
            # keep their original route-table handlers. WS-10's page
            # is the §9.1 register (both tables, seat keeping); WS-1's
            # POST shapes are the same acts through the older form and
            # its gate walk proves them — both stay live, neither
            # shadows the other.
            if path.startswith("/hall/") and not (
                    method == "POST" and path in (
                        "/hall/accounts", "/hall/accounts/reset",
                        "/hall/accounts/close")):
                _run_wsgi(self, admin_app, method, path, query, raw_body, cfg)
                return
            if (path == "/" or path.startswith("/api/")
                    or path in ("/bulk/copies", "/upload")
                    or path.startswith("/act/")
                    or (path.startswith("/file/") and path.endswith("/copy"))):
                _run_wsgi(self, hall_app, method, path, query, raw_body, cfg)
                return
            ctx = RequestContext(cfg=cfg, accounts=accounts, sessions=sessions, form=form, cookies=cookie_dict, account=account, session_token=token, user_agent=self.headers.get("User-Agent", ""), body=raw_body, store=store, stones=stones, hall_store=hall_store, agent_store=agent_store, agent_seats=agent_seats)
            handler = None
            for (m, parts, h) in compiled:
                if m != method:
                    continue
                params = _match(parts, path)
                if params is not None:
                    ctx.path_params = params
                    handler = h
                    break
            if handler is None:
                resp = Response(404, "Not found", {"Content-Type": "text/plain; charset=utf-8"})
            else:
                resp = handler(ctx)
            body = resp.body.encode("utf-8") if isinstance(resp.body, str) else resp.body
            self.send_response(resp.status)
            for k, v in resp.headers.items():
                if isinstance(v, list):
                    for item in v:
                        self.send_header(k, item)
                else:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            self._dispatch("GET")
        def do_POST(self):
            self._dispatch("POST")
        def do_PUT(self):
            self._dispatch("PUT")
        def do_PATCH(self):
            self._dispatch("PATCH")
        def do_DELETE(self):
            self._dispatch("DELETE")
    server = ThreadingHTTPServer((host if host is not None else cfg.host, port if port is not None else cfg.port), Handler)
    server.accounts = accounts
    server.sessions = sessions
    server.store = store
    server.stones = stones
    server.hall_store = hall_store
    server.warden_service = warden_service
    server.agent_web = agent_web
    server.agent_server = agent_server
    server.agent_internal_port = agent_port
    return server


def main():
    from runrit.config import load_config, ensure_dirs
    path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("RUNRIT_CONFIG")
    cfg = load_config(path)
    ensure_dirs(cfg)
    server = build_server(cfg)
    server.serve_forever()


if __name__ == "__main__":
    main()
