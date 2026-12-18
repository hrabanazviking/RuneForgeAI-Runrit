from dataclasses import dataclass, field


@dataclass
class Response:
    status: int
    body: str
    headers: dict = field(default_factory=dict)


def html(body, status=200):
    return Response(status, body, {"Content-Type": "text/html; charset=utf-8"})


def redirect(location):
    return Response(303, "", {"Location": location})


@dataclass
class RequestContext:
    cfg: object = None
    accounts: object = None
    sessions: object = None
    form: dict = field(default_factory=dict)
    cookies: dict = field(default_factory=dict)
    account: object = None
    session_token: object = None
    user_agent: str = ""
    body: bytes = b""
    path_params: dict = field(default_factory=dict)
    store: object = None
    stones: object = None
    hall_store: object = None
    agent_store: object = None
    agent_seats: object = None
