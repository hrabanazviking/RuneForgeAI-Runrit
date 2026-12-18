"""WS-10 test fixture: in-memory ``AccountStore`` for Rúnrit.

This module is the WS-10 test fixture implementing the DESIGN §9
``AccountStore`` seam (see ``runrit.admin.contracts``). It lets the
real admin service and web layer run end-to-end in tests before the
real store lands.

It is a dependency stand-in for the test harness, clearly labelled
as such, and is to be replaced by WS-1/WS-9's real store without the
admin service changing. The admin logic built on top of it is the
real deliverable; this store is not.

Copy semantics: the store stores and returns shallow copies
(``dataclasses.replace``) of every record, so callers cannot mutate
stored state by accident by mutating an object they put in or got
out. Callers that want a change to stick must ``put_*`` it back.
"""

from __future__ import annotations

import dataclasses

from .contracts import (
    AgentSeat,
    DeedEntry,
    HallSettings,
    PassRune,
    Person,
    SessionRecord,
)

__all__ = ["FixtureStore"]


class FixtureStore:
    """In-memory implementation of the ``AccountStore`` protocol.

    Plain dicts/lists only (stdlib). ``put_*`` inserts or replaces by
    primary key (``hall_name`` / ``seat_name`` / ``rune_id`` /
    ``session_id``). Settings are a single stored ``HallSettings``;
    deeds are an append-only list, listed newest-first.
    """

    def __init__(self) -> None:
        self._people: dict[str, Person] = {}
        self._seats: dict[str, AgentSeat] = {}
        self._runes: dict[str, PassRune] = {}
        self._sessions: dict[str, SessionRecord] = {}
        self._deeds: list[DeedEntry] = []
        self._settings: HallSettings | None = None

    # -- people -----------------------------------------------------
    def get_person(self, hall_name: str) -> Person | None:
        person = self._people.get(hall_name)
        return dataclasses.replace(person) if person is not None else None

    def put_person(self, person: Person) -> None:
        self._people[person.hall_name] = dataclasses.replace(person)

    def list_people(self) -> list[Person]:
        return [dataclasses.replace(p) for p in self._people.values()]

    # -- agent seats --------------------------------------------------
    def get_seat(self, seat_name: str) -> AgentSeat | None:
        seat = self._seats.get(seat_name)
        return dataclasses.replace(seat) if seat is not None else None

    def put_seat(self, seat: AgentSeat) -> None:
        self._seats[seat.seat_name] = dataclasses.replace(seat)

    def list_seats(self) -> list[AgentSeat]:
        return [dataclasses.replace(s) for s in self._seats.values()]

    # -- pass-runes ---------------------------------------------------
    def put_rune(self, rune: PassRune) -> None:
        self._runes[rune.rune_id] = dataclasses.replace(rune)

    def get_rune(self, rune_id: str) -> PassRune | None:
        rune = self._runes.get(rune_id)
        return dataclasses.replace(rune) if rune is not None else None

    def list_runes(self, seat_name: str) -> list[PassRune]:
        return [
            dataclasses.replace(r)
            for r in self._runes.values()
            if r.seat_name == seat_name
        ]

    # -- sessions -----------------------------------------------------
    def put_session(self, session: SessionRecord) -> None:
        self._sessions[session.session_id] = dataclasses.replace(session)

    def get_session(self, session_id: str) -> SessionRecord | None:
        session = self._sessions.get(session_id)
        return dataclasses.replace(session) if session is not None else None

    def list_sessions(self, subject: str | None = None) -> list[SessionRecord]:
        sessions = self._sessions.values()
        if subject is not None:
            sessions = [s for s in sessions if s.subject == subject]
        return [dataclasses.replace(s) for s in sessions]

    # -- hall settings --------------------------------------------------
    def get_settings(self) -> HallSettings:
        if self._settings is None:
            return HallSettings()
        return dataclasses.replace(self._settings)

    def put_settings(self, settings: HallSettings) -> None:
        self._settings = dataclasses.replace(settings)

    # -- deeds ----------------------------------------------------------
    def append_deed(self, entry: DeedEntry) -> None:
        self._deeds.append(dataclasses.replace(entry))

    def list_deeds(self, subject: str | None = None, limit: int = 50) -> list[DeedEntry]:
        entries = reversed(self._deeds)
        if subject is not None:
            entries = [e for e in entries if e.subject == subject]
        return [dataclasses.replace(e) for e in list(entries)[:limit]]

    # -- test helpers ---------------------------------------------------
    def dump_state(self) -> dict:
        """Return record counts, for test assertions."""
        return {
            "people": len(self._people),
            "seats": len(self._seats),
            "runes": len(self._runes),
            "sessions": len(self._sessions),
            "deeds": len(self._deeds),
        }
