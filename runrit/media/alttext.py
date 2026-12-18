"""Alt-text display and mending rules for Runrit media (WS-6).

Design: DESIGN.md section 5.4 (the media viewer shows a picture's alt
text and Rune-keepers may mend it) and section 7.2 (roles: Reader <
Rune-keeper < Steward; the owner stands above the grants).

Pictures in this house carry real alt text, never boilerplate: the
viewer shows the alt text itself, and when there is none it says so
honestly instead of passing the file name off as a description.
Stdlib only.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePath

__all__ = [
    "ROLES",
    "MAX_ALT_LENGTH",
    "EMPTY_ALT_MESSAGE",
    "Holder",
    "MendRecord",
    "can_mend",
    "display_alt",
    "mend",
]

#: The role ladder, lowest to highest (DESIGN.md section 7.2, plus the
#: owner, who is listed first in the share dialog and never revoked).
ROLES = ("reader", "rune-keeper", "steward", "owner")

#: Roles allowed to mend alt text: Rune-keeper and above.
_MEND_ROLES = frozenset(("rune-keeper", "steward", "owner"))

#: Maximum length of an alt text, in characters (after stripping).
MAX_ALT_LENGTH = 1000

#: The honest words the viewer shows when a picture has no alt text yet.
EMPTY_ALT_MESSAGE = (
    "No description yet \u2014 add one so every traveller knows this picture."
)


@dataclass(frozen=True)
class Holder:
    """Someone who holds a file: a person or an agent seat.

    The kind (``human`` or ``agent``) is always recorded and never
    hidden; it does not change the ladder -- an agent mends only when
    its role is rune-keeper or above, exactly like a person.
    """

    name: str
    kind: str  # 'human' | 'agent'
    role: str

    def __post_init__(self) -> None:
        if self.kind not in ("human", "agent"):
            raise ValueError(f"holder kind must be 'human' or 'agent', got {self.kind!r}")
        if self.role not in ROLES:
            raise ValueError(f"unknown role {self.role!r}; roles are {ROLES!r}")


def can_mend(role) -> bool:
    """True when *role* may mend alt text (rune-keeper, steward, owner).

    Accepts a role string or a Holder (whose role is used). Reader is
    False, and so is any unknown role -- an agent seat without a grant
    at rune-keeper or above does not mend.
    """
    role_str = getattr(role, "role", role)
    return role_str in _MEND_ROLES


def display_alt(name, alt_text) -> str:
    """The words the media viewer shows for a picture (section 5.4).

    The alt text itself when present; when it is empty (or only
    whitespace, or None), the honest fallback EMPTY_ALT_MESSAGE. The
    picture's *name* is never passed off as a description.
    """
    if alt_text is not None and str(alt_text).strip():
        return alt_text
    return EMPTY_ALT_MESSAGE


@dataclass(frozen=True)
class MendRecord:
    """Audit record of one alt-text mend."""

    mender: str
    kind: str  # 'human' | 'agent', recorded, never hidden
    when: object
    old_alt: object
    new_alt: str
    name: object = None  # file name the alt text belongs to, when known

    @property
    def mender_name(self) -> str:
        return self.mender

    @property
    def old(self):
        return self.old_alt

    @property
    def new(self) -> str:
        return self.new_alt


def mend(holder, old_alt, new_alt, when, name=None, file_name=None) -> MendRecord:
    """Mend a picture's alt text and return its audit MendRecord.

    *name* (alias *file_name*) is the picture's file name, used only to
    refuse the filename-as-alt non-description. Raises PermissionError
    when the holder's role may not mend, and ValueError when the new
    text is over the 1000-character limit or is only the file name
    repeated (case-insensitive). Surrounding whitespace is stripped.
    """
    if not can_mend(holder):
        raise PermissionError(
            f"{getattr(holder, 'name', holder)!r} holds role "
            f"{getattr(holder, 'role', holder)!r} and may not mend alt text; "
            "rune-keeper, steward or owner is required"
        )
    if new_alt is None:
        raise ValueError("new alt text must be text, not None")
    cleaned = str(new_alt).strip()
    if len(cleaned) > MAX_ALT_LENGTH:
        raise ValueError(
            f"alt text is {len(cleaned)} characters; the limit is "
            f"{MAX_ALT_LENGTH} characters"
        )
    effective_name = file_name if file_name is not None else name
    if effective_name:
        candidates = {str(effective_name).strip().lower(), PurePath(str(effective_name)).name.lower()}
        if cleaned.lower() in candidates:
            raise ValueError(
                f"alt text that is only the file name ({effective_name!r}) repeated "
                "is not a description"
            )
    return MendRecord(
        mender=holder.name,
        kind=holder.kind,
        when=when,
        old_alt=old_alt,
        new_alt=cleaned,
        name=effective_name,
    )
