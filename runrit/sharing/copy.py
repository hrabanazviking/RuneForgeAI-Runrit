"""WS-7 user-facing words. Every string here is DESIGN §7's own wording
or a direct instance of its patterns; new wording is marked DRAFT so
Védís can strike or bless it at the gate. Doors never lie (Law 2).
"""
from __future__ import annotations

from datetime import datetime

from .contracts import Role

# §7.3 — the plain warning, spoken in the same breath as the link is made.
# The design's example names Reader; the role is filled with the link's own.
def link_warning(role: Role) -> str:
    return (f"Anyone who holds this link holds {role.value} passage "
            f"to this file — signed in or not.")


# §7.1 — changes announce themselves. The design's example is the
# Rune-keeper line; the Reader/Steward lines follow its pattern (DRAFT).
_ROLE_VERBS = {
    Role.READER: "read",
    Role.RUNE_KEEPER: "carve",
    Role.STEWARD: "carve and keep",
}


def grant_announcement(holder_name: str, role: Role) -> str:
    return f"Granted — {holder_name} may now {_ROLE_VERBS[role]} this file."


def revocation_announcement(holder_name: str) -> str:  # DRAFT — pattern of §7.1
    return f"Revoked — {holder_name} no longer holds passage to this file."


# §7.1 — the revoked editor's words, verbatim.
REVOKED_EDITOR_WORDS = "Your grant was withdrawn by the owner"


# §13 — an expired link's landing says when it died and who to ask.
def expired_link_words(died_at: datetime, owner_name: str) -> str:  # DRAFT pattern
    return (f"This link died on {died_at:%Y-%m-%d at %H:%M}. "
            f"Ask {owner_name} for a new one.")


# §7.2 — the role glosses under the role menu ("doors labelled, always").
ROLE_GLOSSES = {
    Role.READER: "Reader — may read and take copies",
    Role.RUNE_KEEPER: "Rune-keeper — may read and carve",
    Role.STEWARD: "Steward — may read, carve, share onward, and restore stones",
}
