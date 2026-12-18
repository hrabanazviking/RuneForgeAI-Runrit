"""A real client library for the agent web (DESIGN 10, CONTRACT client.py).

An agent uses AgentClient against the token door (server.py). Stdlib
only (urllib). The pass-rune lives only in memory as a constructor
argument: it is never written to disk, never logged, and never
included in an exception message.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request


class AgentClientError(Exception):
    """A refusal from the agent web, carrying the server's error dict.

    .status is the HTTP status; .error is the server's error dict
    {code, message, remedy} so an agent can read the remedy.
    """

    def __init__(self, status, error):
        self.status = status
        self.error = error if isinstance(error, dict) else {"code": "unreadable_error", "message": str(error), "remedy": None}
        code = self.error.get("code", "unknown")
        message = self.error.get("message", "")
        super().__init__(f"{code}: {message}" if message else str(code))

    @property
    def code(self):
        return self.error.get("code")


class AgentClient:
    def __init__(self, base_url, rune=None):
        if not base_url:
            raise ValueError("base_url is required")
        self.base_url = str(base_url).rstrip("/")
        self._rune = rune
        self.budget_remaining = None
        self.seat_id = None

    # -- plumbing ------------------------------------------------------
    def _track_headers(self, headers):
        if headers is None:
            return
        try:
            seat = headers.get("X-Runrit-Seat")
            budget = headers.get("X-Runrit-Budget-Remaining")
        except Exception:
            return
        if seat is not None:
            self.seat_id = seat
        if budget is not None:
            self.budget_remaining = budget

    def _request(self, method, path, body=None, auth=True, raw=False):
        url = self.base_url + path
        headers = {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth and self._rune is not None:
            headers["Authorization"] = f"Bearer {self._rune}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        status = None
        resp_headers = None
        payload = b""
        try:
            with urllib.request.urlopen(req) as resp:
                status = resp.status
                resp_headers = resp.headers
                payload = resp.read()
        except urllib.error.HTTPError as e:
            status = e.code
            resp_headers = e.headers
            payload = e.read()
            self._track_headers(resp_headers)
            self._raise_for_error(status, payload)
        except urllib.error.URLError as e:
            raise AgentClientError(0, {"code": "unreadable_error", "message": f"could not reach the agent web: {e.reason}", "remedy": None}) from None
        self._track_headers(resp_headers)
        if raw:
            return payload
        if not payload:
            return {}
        try:
            return json.loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise AgentClientError(status, {"code": "unreadable_error", "message": "the response was not valid JSON", "remedy": None}) from None

    def _raise_for_error(self, status, payload):
        error = None
        try:
            data = json.loads(payload.decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("error"), dict):
                error = data["error"]
        except (ValueError, UnicodeDecodeError, AttributeError):
            error = None
        if error is None:
            error = {"code": "unreadable_error", "message": "the error response was not the fixed JSON error shape", "remedy": None}
        raise AgentClientError(status, error)

    @staticmethod
    def _q(value):
        return urllib.parse.quote(str(value), safe="")

    @staticmethod
    def _decode_content(result):
        if isinstance(result, dict) and "content_b64" in result:
            try:
                result = dict(result)
                result["content"] = base64.b64decode(result["content_b64"])
            except Exception:
                result = dict(result)
                result["content"] = b""
        return result

    # -- operations ------------------------------------------------------
    def manifest(self):
        return self._request("GET", "/agent/manifest", auth=False)

    def session(self):
        return self._request("POST", "/agent/session")

    def list_files(self, page=1, page_size=50):
        qs = urllib.parse.urlencode({"page": page, "page_size": page_size})
        return self._request("GET", f"/agent/files?{qs}")

    def read_file(self, file_id):
        return self._decode_content(self._request("GET", f"/agent/files/{self._q(file_id)}"))

    def read_stone(self, file_id, stone_id):
        qs = urllib.parse.urlencode({"stone": stone_id})
        return self._decode_content(self._request("GET", f"/agent/files/{self._q(file_id)}?{qs}"))

    def list_stones(self, file_id):
        return self._request("GET", f"/agent/files/{self._q(file_id)}/stones")

    def carve(self, file_id, content, base_stone=None, unconditional=False):
        if isinstance(content, (bytes, bytearray)):
            content = bytes(content).decode("utf-8")
        body = {"content": content, "unconditional": bool(unconditional)}
        if base_stone is not None:
            body["base_stone"] = base_stone
        return self._request("POST", f"/agent/files/{self._q(file_id)}/carve", body=body)

    def restore_stone(self, file_id, stone_id):
        return self._request("POST", f"/agent/files/{self._q(file_id)}/restore", body={"stone": stone_id})

    def share(self, file_id, holder_id, holder_kind, role):
        body = {"holder_id": holder_id, "holder_kind": holder_kind, "role": role}
        return self._request("POST", f"/agent/files/{self._q(file_id)}/share", body=body)

    def revoke_share(self, file_id, holder_id):
        return self._request("POST", f"/agent/files/{self._q(file_id)}/revoke-share", body={"holder_id": holder_id})

    def take_copy(self, file_id):
        return self._request("GET", f"/agent/files/{self._q(file_id)}/copy", raw=True)

    def ledger(self, limit=50):
        qs = urllib.parse.urlencode({"limit": limit})
        return self._request("GET", f"/agent/ledger?{qs}")
