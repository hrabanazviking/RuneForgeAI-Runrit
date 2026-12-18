"""The operations of the agent web (DESIGN 10.3, 10.4, 10.5).

AgentWeb is the heart of the agent surface: every operation takes the
authenticated Seat first (authentication itself is the door's work,
via runes.verify + seats.get_seat; ops receives the Seat), returns
plain dicts (JSON-shaped state, never HTML), and raises
errors.AgentError on refusal.

Access judgement lives in one place: seats.check(seat, power, store,
file_id) - None means allowed; a sentence means denial, and ops turns
that sentence into errors.scope_denied naming the seat's keeper.

There is no anonymous work in this hall (DESIGN 10.5): every success
is ledgered under the seat's own name, and every refusal is ledgered
BEFORE it is raised (DEED_REFUSED, or DEED_CARVE_REFUSED for carve).
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone

from . import errors, vocab
from .store import Grant


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentWeb:
    def __init__(self, store, seats, runes, ledger):
        self.store = store
        self.seats = seats
        self.runes = runes
        self.ledger = ledger

    # --- ledger helpers ----------------------------------------------
    def _record(self, seat, kind, file_id=None, stone_id=None, detail=""):
        if self.ledger is not None and seat is not None:
            self.ledger.record(seat.seat_id, seat.name, kind,
                               file_id=file_id, stone_id=stone_id,
                               detail=detail)

    def _refuse(self, seat, err, file_id=None, stone_id=None,
                kind=vocab.DEED_REFUSED):
        """Ledger a refusal BEFORE raising it (DESIGN 10.5)."""
        self._record(seat, kind, file_id=file_id, stone_id=stone_id,
                     detail=err.message)
        raise err

    # --- access helpers ------------------------------------------------
    def _require_open(self, seat, file_id=None, stone_id=None,
                      kind=vocab.DEED_REFUSED):
        if seat is None:
            err = errors.bad_request("no authenticated seat was given")
            raise err
        if getattr(seat, "closed", False):
            self._refuse(seat, errors.seat_closed(seat.name),
                         file_id=file_id, stone_id=stone_id, kind=kind)

    def _visible(self, seat, entry) -> bool:
        """May this seat even know the file exists? Visibility is read
        reach: owner, whole-Store reach, or any grant (every grant role
        carries read). Files beyond visibility answer file_not_found,
        so existence never leaks beyond the seat's reach."""
        if entry is None:
            return False
        if entry.owner_id == seat.seat_id:
            return True
        if seat.reach == vocab.REACH_STORE:
            return True
        return self.store.role_of(entry.file_id, seat.seat_id) is not None

    def _get_visible_file(self, seat, file_id, kind=vocab.DEED_REFUSED):
        entry = self.store.get_file(file_id)
        if entry is None or not self._visible(seat, entry):
            self._refuse(seat, errors.file_not_found(file_id),
                         file_id=file_id, kind=kind)
        return entry

    def _check(self, seat, power, file_id, kind=vocab.DEED_REFUSED,
               stone_id=None):
        """The one place access is judged: seats.check."""
        sentence = self.seats.check(seat, power, self.store, file_id)
        if sentence is not None:
            self._refuse(seat, errors.scope_denied(sentence, seat.keeper_name),
                         file_id=file_id, stone_id=stone_id, kind=kind)

    def _check_read(self, seat, file_id, kind=vocab.DEED_REFUSED):
        """Read judgement without leaking existence: a file the seat
        cannot reach at all has already answered file_not_found via
        _get_visible_file; here a visible file whose read is denied
        (e.g. the seat lacks the read power) is a scope denial."""
        self._check(seat, vocab.POWER_READ, file_id, kind=kind)

    def _check_share(self, seat, entry, kind=vocab.DEED_REFUSED):
        """Share needs POWER_SHARE at seat level AND a file role
        carrying 'share' (owner or steward). seats.check covers the
        seat power and the granted-role case; the explicit role check
        also closes the whole-Store-reach road, which reach alone
        must not turn into a right to share another's file."""
        sentence = self.seats.check(seat, vocab.POWER_SHARE, self.store,
                                    entry.file_id)
        if sentence is not None:
            self._refuse(seat, errors.scope_denied(sentence, seat.keeper_name),
                         file_id=entry.file_id, kind=kind)
        role = self.store.role_of(entry.file_id, seat.seat_id)
        role_powers = (vocab.OWNER_POWERS if role == "owner"
                       else vocab.ROLE_POWERS.get(role, frozenset()))
        if vocab.POWER_SHARE not in role_powers:
            sentence = (f"The seat '{seat.name}' holds "
                        f"{('the ' + repr(role) + ' role') if role else 'no role'} "
                        f"on file '{entry.file_id}', which does not include "
                        f"the 'share' power; ask the file's owner for a "
                        f"steward grant or ask its keeper {seat.keeper_name} "
                        f"about its scope.")
            self._refuse(seat, errors.scope_denied(sentence, seat.keeper_name),
                         file_id=entry.file_id, kind=kind)

    def _holders(self, entry) -> list[dict]:
        holders = [{"holder_id": entry.owner_id,
                    "holder_kind": entry.owner_kind,
                    "role": "owner"}]
        holders.extend(g.to_dict() for g in self.store.grants_for(entry.file_id))
        return holders

    # --- operations ----------------------------------------------------
    def session(self, seat) -> dict:
        self._require_open(seat)
        self._record(seat, vocab.DEED_SESSION,
                     detail="session opened")
        seat_dict = {
            "id": seat.seat_id,
            "seat_id": seat.seat_id,
            "name": seat.name,
            "keeper_id": seat.keeper_id,
            "keeper_name": seat.keeper_name,
            "reach": seat.reach,
            "powers": sorted(seat.powers),
        }
        return {"seat": seat_dict,
                "powers": sorted(seat.powers),
                "reach": seat.reach,
                "budget_per_day": seat.budget_per_day}

    def list_files(self, seat, page=1, page_size=50) -> dict:
        self._require_open(seat)
        if vocab.POWER_READ not in seat.powers:
            sentence = self.seats.check(seat, vocab.POWER_READ, self.store, "")
            if sentence is None:
                sentence = (f"The seat '{seat.name}' does not hold the "
                            f"'read' power; its keeper {seat.keeper_name} "
                            f"can widen its scope.")
            self._refuse(seat, errors.scope_denied(sentence, seat.keeper_name))
        try:
            page = int(page)
            page_size = int(page_size)
        except (TypeError, ValueError):
            self._refuse(seat, errors.bad_request("page and page_size must be numbers"))
        if page < 1 or page_size < 1:
            self._refuse(seat, errors.bad_request("page and page_size must be at least 1"))
        visible = []
        for entry in self.store.list_files():
            if self.seats.check(seat, vocab.POWER_READ, self.store,
                                entry.file_id) is None:
                visible.append(entry)
        total = len(visible)
        start = (page - 1) * page_size
        chunk = visible[start:start + page_size]
        self._record(seat, vocab.DEED_LIST,
                     detail=f"listed {len(chunk)} of {total} files")
        return {"files": [e.to_dict() for e in chunk],
                "page": page, "page_size": page_size, "total": total}

    def read_file(self, seat, file_id) -> dict:
        self._require_open(seat, file_id=file_id)
        entry = self._get_visible_file(seat, file_id)
        self._check_read(seat, file_id)
        got = self.store.read_current(file_id)
        if got is None:
            self._refuse(seat, errors.file_not_found(file_id), file_id=file_id)
        stone, content = got
        self._record(seat, vocab.DEED_READ, file_id=file_id,
                     stone_id=stone.stone_id, detail="read current stone")
        return {"file": entry.to_dict(), "stone": stone.to_dict(),
                "content_b64": base64.b64encode(content).decode("ascii"),
                "content_hash": stone.content_hash}

    def read_stone(self, seat, file_id, stone_id) -> dict:
        self._require_open(seat, file_id=file_id, stone_id=stone_id)
        entry = self._get_visible_file(seat, file_id, kind=vocab.DEED_REFUSED)
        self._check_read(seat, file_id)
        got = self.store.get_stone(file_id, stone_id)
        if got is None:
            self._refuse(seat, errors.stone_not_found(file_id, stone_id),
                         file_id=file_id, stone_id=stone_id)
        stone, content = got
        self._record(seat, vocab.DEED_READ_STONE, file_id=file_id,
                     stone_id=stone.stone_id, detail="read stone")
        return {"file": entry.to_dict(), "stone": stone.to_dict(),
                "content_b64": base64.b64encode(content).decode("ascii"),
                "content_hash": stone.content_hash}

    def list_stones(self, seat, file_id) -> dict:
        self._require_open(seat, file_id=file_id)
        entry = self._get_visible_file(seat, file_id)
        self._check_read(seat, file_id)
        stones = self.store.list_stones(file_id)
        self._record(seat, vocab.DEED_LIST, file_id=file_id,
                     detail=f"listed {len(stones)} stones")
        return {"file_id": file_id,
                "stones": [s.to_dict() for s in stones]}

    def carve(self, seat, file_id, content: bytes, base_stone=None,
              unconditional=False) -> dict:
        refused = vocab.DEED_CARVE_REFUSED
        self._require_open(seat, file_id=file_id, kind=refused)
        # Carving a file the seat cannot read at all answers
        # file_not_found: existence does not leak beyond reach.
        entry = self._get_visible_file(seat, file_id, kind=refused)
        self._check(seat, vocab.POWER_CARVE, file_id, kind=refused)
        if isinstance(content, str):
            content = content.encode("utf-8")
        content = bytes(content)
        current_stone = entry.current_stone
        if base_stone is not None:
            # THE 10.4 LAW: a carving based on a stone the file has
            # moved past is refused, never applied.
            if base_stone != current_stone:
                self._refuse(seat, errors.stone_stale(base_stone, current_stone),
                             file_id=file_id, stone_id=base_stone, kind=refused)
            displaced_stone = base_stone
        elif unconditional:
            if vocab.POWER_CARVE_UNCONDITIONAL not in seat.powers:
                sentence = (f"The seat '{seat.name}' does not hold the "
                            f"'carve-unconditional' power; its keeper "
                            f"{seat.keeper_name} can widen its scope.")
                self._refuse(seat, errors.scope_denied(sentence, seat.keeper_name),
                             file_id=file_id, kind=refused)
            displaced_stone = current_stone
        else:
            self._refuse(
                seat,
                errors.bad_request(
                    "a carving must name the stone it is based on: pass "
                    "base_stone naming the stone your carving is based "
                    "on, or carve unconditional=True where your seat's "
                    "powers include carve-unconditional"),
                file_id=file_id, kind=refused)
        try:
            stone = self.store.carve(file_id, seat.seat_id, vocab.KIND_AGENT,
                                     content)
        except KeyError:
            self._refuse(seat, errors.file_not_found(file_id),
                         file_id=file_id, kind=refused)
        entry = self.store.get_file(file_id) or entry
        self._record(seat, vocab.DEED_CARVE, file_id=file_id,
                     stone_id=stone.stone_id,
                     detail=f"displaced {displaced_stone}")
        return {"file": entry.to_dict(), "stone": stone.to_dict(),
                "displaced_stone": displaced_stone}

    def restore_stone(self, seat, file_id, stone_id) -> dict:
        self._require_open(seat, file_id=file_id, stone_id=stone_id)
        entry = self._get_visible_file(seat, file_id)
        self._check(seat, vocab.POWER_RESTORE, file_id, stone_id=stone_id)
        if self.store.get_stone(file_id, stone_id) is None:
            self._refuse(seat, errors.stone_not_found(file_id, stone_id),
                         file_id=file_id, stone_id=stone_id)
        try:
            stone = self.store.restore(file_id, stone_id, seat.seat_id,
                                       vocab.KIND_AGENT)
        except KeyError:
            self._refuse(seat, errors.stone_not_found(file_id, stone_id),
                         file_id=file_id, stone_id=stone_id)
        entry = self.store.get_file(file_id) or entry
        self._record(seat, vocab.DEED_RESTORE, file_id=file_id,
                     stone_id=stone.stone_id,
                     detail=f"restore of {stone_id}")
        return {"file": entry.to_dict(), "stone": stone.to_dict()}

    def share(self, seat, file_id, holder_id, holder_kind, role) -> dict:
        self._require_open(seat, file_id=file_id)
        entry = self._get_visible_file(seat, file_id)
        self._check_share(seat, entry)
        if role not in vocab.ROLES:
            self._refuse(seat, errors.bad_request(
                f"unknown role {role!r}; roles are {', '.join(vocab.ROLES)}"),
                file_id=file_id)
        if holder_id == seat.seat_id:
            self._refuse(seat, errors.bad_request(
                "you cannot grant this file to yourself; you already "
                "hold your seat's passage to it - grant it to another "
                "account instead"), file_id=file_id)
        # NOTE (seam): whether holder_id names a real account is the
        # admin layer's judgement, not ops'; no account registry is
        # invented here. The grant is recorded exactly as given.
        grant = Grant(file_id=file_id, holder_id=holder_id,
                      holder_kind=holder_kind, role=role,
                      granted_by=seat.seat_id, granted_at=_now_iso())
        self.store.add_grant(grant)
        self._record(seat, vocab.DEED_SHARE, file_id=file_id,
                     detail=f"granted {role} to {holder_id}")
        return {"file": entry.to_dict(), "holders": self._holders(entry)}

    def revoke_share(self, seat, file_id, holder_id) -> dict:
        self._require_open(seat, file_id=file_id)
        entry = self._get_visible_file(seat, file_id)
        self._check_share(seat, entry)
        removed = self.store.remove_grant(file_id, holder_id)
        if not removed:
            self._refuse(seat, errors.bad_request(
                f"no grant to holder '{holder_id}' on file '{file_id}' "
                f"exists to revoke"), file_id=file_id)
        self._record(seat, vocab.DEED_REVOKE_SHARE, file_id=file_id,
                     detail=f"revoked grant of {holder_id}")
        return {"file": entry.to_dict(), "holders": self._holders(entry)}

    def take_copy(self, seat, file_id):
        self._require_open(seat, file_id=file_id)
        entry = self._get_visible_file(seat, file_id)
        self._check_read(seat, file_id)
        got = self.store.read_current(file_id)
        if got is None:
            self._refuse(seat, errors.file_not_found(file_id), file_id=file_id)
        stone, content = got
        self._record(seat, vocab.DEED_COPY, file_id=file_id,
                     stone_id=stone.stone_id, detail="took a copy")
        return (entry, stone, content)
