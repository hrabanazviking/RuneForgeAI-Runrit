import os
import sys
from http import cookies as http_cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from runrit.web import RequestContext, Response


def build_server(cfg, host=None, port=None):
    from runrit.accounts import AccountStore
    from runrit.sessions import SessionStore
    from runrit import door
    db_path = cfg.data_root / "accounts.db"
    accounts = AccountStore(db_path)
    sessions = SessionStore(db_path, session_days=cfg.session_days)
    for store in (accounts, sessions):
        init = getattr(store, "init_schema", None)
        if callable(init):
            init()
    route_table = list(door.routes())
    try:
        from runrit import account as account_mod
        route_table += list(account_mod.routes())
    except ImportError:
        pass
    routes_map = {(m, p): h for (m, p, h) in route_table}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass
        def _dispatch(self, method):
            path = self.path.split("?", 1)[0]
            form = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length else ""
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
            ctx = RequestContext(cfg=cfg, accounts=accounts, sessions=sessions, form=form, cookies=cookie_dict, account=account, session_token=token, user_agent=self.headers.get("User-Agent", ""))
            handler = routes_map.get((method, path))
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
    server = ThreadingHTTPServer((host if host is not None else cfg.host, port if port is not None else cfg.port), Handler)
    server.accounts = accounts
    server.sessions = sessions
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
