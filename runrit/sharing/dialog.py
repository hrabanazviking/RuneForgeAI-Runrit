"""WS-7 Share dialog view-model — pure data for the Hall (WS-3) to render.

DESIGN §7.1: the Share dialog. No I/O, no clocks except a passed-in `now`.
"""
from __future__ import annotations

from datetime import datetime

from . import copy
from .contracts import AccountKind, HolderView, LinkLanding, LinkShare, LinkState, Role


def role_menu() -> list[dict]:
    ladder = [Role.READER, Role.RUNE_KEEPER, Role.STEWARD]
    return [{"role": role, "label": role.value, "gloss": copy.ROLE_GLOSSES[role]} for role in ladder]


def holders_rows(holders: list[HolderView]) -> list[dict]:
    rows = []
    for holder in holders:
        is_owner = bool(holder.is_owner)
        rows.append({
            "name": holder.account.hall_name,
            "kind": "person" if holder.account.kind is AccountKind.HUMAN else "agent",
            "is_owner": is_owner,
            "role_label": "Owner" if is_owner else holder.role.value,
            "gloss": None if is_owner else copy.ROLE_GLOSSES[holder.role],
            "can_revoke": not is_owner,
        })
    return rows


def link_rows(links: list[LinkShare], now: datetime) -> list[dict]:
    rows = []
    for link in links:
        if link.revoked_at:
            state = "revoked"
        elif link.expires_at and now >= link.expires_at:
            state = "expired"
        else:
            state = "live"
        rows.append({
            "role_label": link.role.value,
            "warning": copy.link_warning(link.role),
            "expires_words": "never dies" if link.expires_at is None else f"dies {link.expires_at:%Y-%m-%d}",
            "state": state,
        })
    return rows


def expired_landing_words(landing: LinkLanding) -> str | None:
    if landing.state is LinkState.EXPIRED:
        return copy.expired_link_words(landing.died_at, landing.owner.hall_name)
    return None
