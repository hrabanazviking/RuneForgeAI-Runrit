"""WS-10 contract seam for Rúnrit administration.

This module is the WS-10 contract seam per DESIGN §9.1/§9.3/§5.5.
It fixes the administration data model and the ``AccountStore``
protocol that the warden surfaces build against, ahead of the real
implementations in WS-1 (accounts) and WS-9 (agent web).

Names of people and seats share one register namespace (share-dialog
completion, §7.1): a hall name and a seat name live in the same
register and must not collide.

Pass-rune secrets are never stored — only hashes and prefixes.  A
``PassRune`` carries the rune's ``secret_hash`` and the ``prefix``
(the first letters shown in the register — never the secret itself).
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
import typing


def now() -> datetime.datetime:
    """Return a timezone-aware UTC now."""
    return datetime.datetime.now(datetime.timezone.utc)


class Kind(enum.Enum):
    PERSON = "person"
    AGENT = "agent"


class Reach(enum.Enum):
    GRANTED_ONLY = "granted-only"
    WHOLE_STORE = "whole-store"


POWERS: frozenset[str] = frozenset({"read", "carve", "share", "restore"})

DEFAULT_SEAT_POWERS: frozenset[str] = frozenset({"read", "carve"})

LINK_SHARE_POLICIES: tuple[str, ...] = ("allowed", "wardens-only")


@dataclasses.dataclass
class Person:
    hall_name: str
    display_name: str
    password_hash: str
    is_warden: bool = False
    must_change_password: bool = False
    closed: bool = False
    created_at: datetime.datetime = dataclasses.field(default_factory=now)
    last_seen_at: datetime.datetime | None = None


@dataclasses.dataclass
class AgentSeat:
    seat_name: str
    keeper: str
    reach: Reach = Reach.GRANTED_ONLY
    powers: frozenset[str] = DEFAULT_SEAT_POWERS
    closed: bool = False
    created_at: datetime.datetime = dataclasses.field(default_factory=now)


@dataclasses.dataclass
class PassRune:
    rune_id: str
    seat_name: str
    prefix: str
    secret_hash: str
    created_at: datetime.datetime = dataclasses.field(default_factory=now)
    last_used_at: datetime.datetime | None = None
    revoked_at: datetime.datetime | None = None

    @property
    def active(self) -> bool:
        return self.revoked_at is None


@dataclasses.dataclass
class SessionRecord:
    session_id: str
    subject: str
    kind: Kind
    device_words: str = ""
    started_at: datetime.datetime = dataclasses.field(default_factory=now)
    last_seen_at: datetime.datetime = dataclasses.field(default_factory=now)
    revoked: bool = False


@dataclasses.dataclass
class HallSettings:
    store_display_name: str = "The Store"
    link_share_policy: str = "allowed"
    trash_span_days: int = 30


@dataclasses.dataclass
class DeedEntry:
    actor: str
    deed: str
    subject: str
    detail: str = ""
    at: datetime.datetime = dataclasses.field(default_factory=now)


class AccountStore(typing.Protocol):
    """The seam WS-1/WS-9 will implement for real.

    WS-10's fixture store implements this protocol now so the warden
    surfaces can be built and proven against it.
    """

    def get_person(self, hall_name: str) -> Person | None:
        ...

    def put_person(self, person: Person) -> None:
        ...

    def list_people(self) -> list[Person]:
        ...

    def get_seat(self, seat_name: str) -> AgentSeat | None:
        ...

    def put_seat(self, seat: AgentSeat) -> None:
        ...

    def list_seats(self) -> list[AgentSeat]:
        ...

    def put_rune(self, rune: PassRune) -> None:
        ...

    def get_rune(self, rune_id: str) -> PassRune | None:
        ...

    def list_runes(self, seat_name: str) -> list[PassRune]:
        ...

    def put_session(self, session: SessionRecord) -> None:
        ...

    def get_session(self, session_id: str) -> SessionRecord | None:
        ...

    def list_sessions(self, subject: str | None = None) -> list[SessionRecord]:
        ...

    def get_settings(self) -> HallSettings:
        ...

    def put_settings(self, settings: HallSettings) -> None:
        ...

    def append_deed(self, entry: DeedEntry) -> None:
        ...

    def list_deeds(self, subject: str | None = None, limit: int = 50) -> list[DeedEntry]:
        ...
