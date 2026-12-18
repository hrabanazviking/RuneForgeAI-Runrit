"""The fixed error shape of the agent web (DESIGN 10.3).

Every refusal is a JSON-shaped object: a code, a sentence for the log,
and the remedy where one exists (DESIGN 2, Law 2: every door tells
where it leads - in the agent's idiom, an error names its remedy).
"""
from __future__ import annotations

import json


class AgentError(Exception):
    """An honest refusal or failure on the agent surface.

    Carries the fixed wire shape: {"error": {code, message, remedy}}.
    `http_status` is the status the token door answers with.
    """

    def __init__(self, code: str, message: str, remedy: str | None = None,
                 http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.remedy = remedy
        self.http_status = http_status

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message,
                          "remedy": self.remedy}}

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


# --- The vocabulary of refusals (DESIGN 10.1, 10.4, 10.5, 13) ---

def rune_unknown() -> AgentError:
    return AgentError(
        "rune_unknown",
        "That pass-rune is not known to this hall.",
        "Check the rune's letters; if it was never cut for you, ask your "
        "keeper to cut one.",
        http_status=401)


def rune_revoked(revoked_at: str, revoked_by: str) -> AgentError:
    return AgentError(
        "rune_revoked",
        f"This pass-rune was revoked at {revoked_at} by {revoked_by}.",
        "Ask your keeper to cut a new pass-rune; a revoked rune is never "
        "un-revoked.",
        http_status=401)


def rune_expired(expired_at: str) -> AgentError:
    return AgentError(
        "rune_expired",
        f"This pass-rune expired at {expired_at}.",
        "Ask your keeper to cut a new pass-rune.",
        http_status=401)


def seat_closed(seat_name: str) -> AgentError:
    return AgentError(
        "seat_closed",
        f"The agent seat '{seat_name}' is closed; its runes no longer answer.",
        "A closed seat is ended by a person's act. Speak to the hall-warden.",
        http_status=403)


def scope_denied(what: str, keeper_name: str) -> AgentError:
    return AgentError(
        "scope_denied",
        f"Your seat's scope does not include: {what}.",
        f"Your keeper ({keeper_name}) can widen your scope on the human "
        "web; a seat cannot widen its own.",
        http_status=403)


def stone_stale(base_stone: str, current_stone: str) -> AgentError:
    return AgentError(
        "stone_stale",
        f"Your carving is based on stone {base_stone}, but the file has "
        f"moved: its current stone is {current_stone}. The carving was "
        "refused, not applied - no words were overwritten.",
        f"Re-read the file at stone {current_stone}, re-base your carving "
        "on it, and try again.",
        http_status=409)


def file_not_found(file_id: str) -> AgentError:
    return AgentError(
        "file_not_found",
        f"No file with id '{file_id}' is visible to your seat.",
        "List the Store to see the files your seat may reach.",
        http_status=404)


def stone_not_found(file_id: str, stone_id: str) -> AgentError:
    return AgentError(
        "stone_not_found",
        f"File '{file_id}' has no stone named '{stone_id}'.",
        "List the file's Stone Row to see its stones' true names.",
        http_status=404)


def bad_request(what: str) -> AgentError:
    return AgentError("bad_request", f"The request is not shaped as the hall expects: {what}.",
                      "The manifest at /agent/manifest describes every operation's true shape.",
                      http_status=400)
