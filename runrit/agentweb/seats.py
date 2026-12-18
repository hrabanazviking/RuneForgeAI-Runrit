"""Agent seats and scopes (DESIGN 9.3, 10.5, 14 decision 6).

A seat is created by a person's act. This registry is the admin-side
instrument the human web calls; the agent surface never exposes it.
A seat can NEVER mint its own pass-runes (no such method exists here)
and can NEVER widen its own scope: widen() requires a human actor who
is the seat's keeper or a warden, and refuses everyone else with
errors.scope_denied naming the keeper.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import errors, vocab


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Seat:
    seat_id: str
    name: str
    keeper_id: str
    keeper_name: str
    reach: str = vocab.REACH_GRANTED
    powers: frozenset = field(default_factory=lambda: frozenset({vocab.POWER_READ, vocab.POWER_CARVE}))
    closed: bool = False
    created_at: str = field(default_factory=_now_iso)
    budget_per_day: int | None = None

    def to_dict(self) -> dict:
        return {
            "seat_id": self.seat_id, "name": self.name,
            "keeper_id": self.keeper_id, "keeper_name": self.keeper_name,
            "reach": self.reach, "powers": sorted(self.powers),
            "closed": self.closed, "created_at": self.created_at,
            "budget_per_day": self.budget_per_day,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Seat":
        return cls(
            seat_id=d["seat_id"], name=d["name"],
            keeper_id=d["keeper_id"], keeper_name=d["keeper_name"],
            reach=d.get("reach", vocab.REACH_GRANTED),
            powers=frozenset(d.get("powers", (vocab.POWER_READ, vocab.POWER_CARVE))),
            closed=bool(d.get("closed", False)),
            created_at=d.get("created_at") or _now_iso(),
            budget_per_day=d.get("budget_per_day"),
        )


class SeatRegistry:
    """Admin-side registry of agent seats. Optional JSON persistence
    at a caller-supplied path (outside the repo)."""

    def __init__(self, path: str | None = None):
        self._path = path
        self._seats: dict[str, Seat] = {}
        self._seq = 0
        self._budget_counts: dict[str, int] = {}  # "seat_id|day" -> used
        if self._path and os.path.exists(self._path):
            self._load()

    # --- persistence -------------------------------------------------
    def _load(self) -> None:
        with open(self._path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self._seq = int(data.get("seq", 0))
        self._seats = {sid: Seat.from_dict(d) for sid, d in data.get("seats", {}).items()}
        self._budget_counts = {str(k): int(v) for k, v in data.get("budget_counts", {}).items()}

    def _save(self) -> None:
        if not self._path:
            return
        data = {"seq": self._seq,
                "seats": {sid: s.to_dict() for sid, s in self._seats.items()},
                "budget_counts": self._budget_counts}
        parent = os.path.dirname(os.path.abspath(self._path))
        os.makedirs(parent, exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp, self._path)

    # --- creation / lookup / closing ---------------------------------
    def create_seat(self, name, keeper_id, keeper_name, reach=vocab.REACH_GRANTED,
                    powers=None, budget_per_day=None, created_at=None) -> Seat:
        if reach not in vocab.REACHES:
            raise errors.bad_request(f"unknown reach {reach!r}; reaches are {', '.join(vocab.REACHES)}")
        if powers is None:
            powers_set = frozenset({vocab.POWER_READ, vocab.POWER_CARVE})
        else:
            powers_set = frozenset(powers)
        unknown = powers_set - frozenset(vocab.SEAT_POWERS)
        if unknown:
            raise errors.bad_request(f"unknown seat powers: {', '.join(sorted(unknown))}")
        self._seq += 1
        seat_id = f"seat-{self._seq:04d}"
        seat = Seat(seat_id=seat_id, name=name, keeper_id=keeper_id,
                    keeper_name=keeper_name, reach=reach, powers=powers_set,
                    closed=False, created_at=created_at or _now_iso(),
                    budget_per_day=budget_per_day)
        self._seats[seat_id] = seat
        self._save()
        return seat

    def get_seat(self, seat_id) -> Seat | None:
        return self._seats.get(seat_id)

    # Allow list for completeness / ops convenience
    def list_seats(self) -> list:
        return list(self._seats.values())

    def close_seat(self, seat_id, actor_id=None) -> Seat:
        seat = self._seats.get(seat_id)
        if seat is None:
            raise errors.bad_request(f"no seat with id {seat_id!r}")
        seat.closed = True
        self._save()
        return seat

    # --- widening: a human keeper/warden act only --------------------
    def widen(self, seat_id, actor_id=None, actor_kind=None, *args, **kwargs) -> Seat:
        """Widen a seat's scope. Only a human keeper or warden may do this.

        Flexible call shapes supported:
          widen(seat_id, actor_id, actor_kind, reach=..., powers=...)
          widen(seat_id, actor_id=..., actor_kind='human', add_powers=...)
          widen(seat_id, actor=..., actor_kind=..., is_warden=True)
        Raises errors.scope_denied (naming the keeper) for any other actor,
        including the seat itself (actor_kind='agent').
        """
        # Positional extras: widen(seat_id, actor_id, actor_kind, reach, powers)
        reach = kwargs.pop("reach", None)
        powers = kwargs.pop("powers", None)
        if len(args) >= 1 and reach is None:
            reach = args[0]
        if len(args) >= 2 and powers is None:
            powers = args[1]
        add_powers = kwargs.pop("add_powers", None)
        actor = kwargs.pop("actor", None)
        if actor_id is None and actor is not None:
            actor_id = actor
        if actor_kind is None:
            actor_kind = kwargs.pop("actor_kind", None)
        is_warden = bool(kwargs.pop("is_warden", False) or kwargs.pop("warden", False) or kwargs.pop("is_warden_flag", False))
        # Also accept warden passed as actor_kind/role hint in kwargs
        if kwargs.pop("as_warden", False):
            is_warden = True
        budget = kwargs.pop("budget_per_day", None)
        budget_given = "budget_per_day" in kwargs or budget is not None
        # If budget explicitly passed (even None) via sentinel handling:
        # The pop above loses distinction; treat non-None as set, and an
        # explicit 'set_budget' kwarg may set None.
        if "set_budget_per_day" in kwargs:
            budget = kwargs.pop("set_budget_per_day")
            budget_given = True
        if kwargs:
            raise errors.bad_request(f"unknown widen arguments: {', '.join(sorted(kwargs))}")
        seat = self._seats.get(seat_id) if isinstance(seat_id, str) else seat_id
        if seat is None:
            raise errors.bad_request(f"no seat with id {seat_id!r}")
        # Resolve seat object if an id-string for a Seat instance was passed
        if not isinstance(seat, Seat):
            raise errors.bad_request(f"no seat with id {seat_id!r}")
        is_keeper = actor_id is not None and actor_id == seat.keeper_id
        if actor_kind != vocab.KIND_HUMAN or not (is_keeper or is_warden):
            what_parts = []
            if reach is not None and reach != seat.reach:
                what_parts.append(f"reach to {reach!r}")
            if powers is not None:
                what_parts.append(f"powers {sorted(frozenset(powers))}")
            if add_powers is not None:
                what_parts.append(f"powers {sorted(frozenset(add_powers))}")
            if not what_parts:
                what_parts.append("widening this seat's scope")
            raise errors.scope_denied(", ".join(what_parts), seat.keeper_name)
        if reach is not None:
            if reach not in vocab.REACHES:
                raise errors.bad_request(f"unknown reach {reach!r}")
            seat.reach = reach
        if powers is not None:
            powers_set = frozenset(powers)
            unknown = powers_set - frozenset(vocab.SEAT_POWERS)
            if unknown:
                raise errors.bad_request(f"unknown seat powers: {', '.join(sorted(unknown))}")
            seat.powers = powers_set
        if add_powers is not None:
            add_set = frozenset(add_powers)
            unknown = add_set - frozenset(vocab.SEAT_POWERS)
            if unknown:
                raise errors.bad_request(f"unknown seat powers: {', '.join(sorted(unknown))}")
            seat.powers = frozenset(set(seat.powers) | set(add_set))
        if budget_given and budget is not None:
            seat.budget_per_day = budget
        elif "set_budget_per_day" in locals() and budget_given:
            seat.budget_per_day = budget
        self._save()
        return seat

    # --- the scope check (DESIGN 10.5) --------------------------------
    def check(self, seat, power, store, file_id) -> str | None:
        """Return None when allowed, else a plain sentence naming what
        is missing. `seat` may be a Seat or a seat_id string."""
        if isinstance(seat, str):
            seat_obj = self._seats.get(seat)
            if seat_obj is None:
                return f"No seat with id '{seat}' exists; ask a keeper to create one."
            seat = seat_obj
        if seat is None:
            return "No seat was given; a seat is needed to act in the hall."
        if seat.closed:
            return (f"The seat '{seat.name}' is closed; its keeper {seat.keeper_name} "
                    f"cannot reopen it - a closed seat is ended by a person's act.")
        if power not in seat.powers:
            return (f"The seat '{seat.name}' does not hold the '{power}' power; "
                    f"its keeper {seat.keeper_name} can widen its scope.")
        # File reach
        role = None
        if store is not None:
            role_of = getattr(store, "role_of", None)
            if callable(role_of):
                role = role_of(file_id, seat.seat_id)
            elif hasattr(store, "grants_held_by"):
                for g in store.grants_held_by(seat.seat_id):
                    if getattr(g, "file_id", None) == file_id:
                        role = getattr(g, "role", None)
                        break
                # owner check via get_file if available
                if role is None and hasattr(store, "get_file"):
                    entry = store.get_file(file_id)
                    if entry is not None and getattr(entry, "owner_id", None) == seat.seat_id:
                        role = "owner"
        if role == "owner":
            return None
        if seat.reach == vocab.REACH_STORE:
            return None
        if role is not None:
            role_powers = vocab.ROLE_POWERS.get(role, frozenset())
            if power in role_powers:
                return None
            return (f"The seat '{seat.name}' holds the '{role}' role on file '{file_id}', "
                    f"which does not include the '{power}' power; "
                    f"ask the file's owner for a wider grant or ask its keeper "
                    f"{seat.keeper_name} about its scope.")
        return (f"The seat '{seat.name}' has no grant on file '{file_id}' and its reach "
                f"is '{seat.reach}'; ask the file's owner for a grant or its keeper "
                f"{seat.keeper_name} to widen its reach to the whole Store.")

    # --- per-day request budget ---------------------------------------
    def note_budget_use(self, seat_id, day) -> int | None:
        """Record one request for `day` (a date string) and return the
        remaining budget for that day, or None when unlimited."""
        seat = self._seats.get(seat_id) if isinstance(seat_id, str) else seat_id
        if seat is None:
            raise errors.bad_request(f"no seat with id {seat_id!r}")
        sid = seat.seat_id if isinstance(seat, Seat) else seat_id
        key = f"{sid}|{day}"
        used = self._budget_counts.get(key, 0) + 1
        self._budget_counts[key] = used
        self._save()
        if seat.budget_per_day is None:
            return None
        remaining = seat.budget_per_day - used
        return remaining if remaining > 0 else 0

    def budget_remaining(self, seat_id, day) -> int | None:
        seat = self._seats.get(seat_id) if isinstance(seat_id, str) else seat_id
        if seat is None:
            raise errors.bad_request(f"no seat with id {seat_id!r}")
        if seat.budget_per_day is None:
            return None
        sid = seat.seat_id if isinstance(seat, Seat) else seat_id
        used = self._budget_counts.get(f"{sid}|{day}", 0)
        remaining = seat.budget_per_day - used
        return remaining if remaining > 0 else 0
