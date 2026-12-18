"""Pass-runes: the token door's keys (DESIGN 9.3, 10.1).

A pass-rune is shown ONCE, at issue() - the return value is the only
place the secret ever exists outside the bearer's hands.  The registry
stores only a scrypt hash plus its salt (hashlib.scrypt, stdlib), never
the secret in clear, never logged, never persisted in clear.

verify() raises the honest refusals from errors.py:
  - rune_unknown   - no rune matches the presented secret
  - rune_revoked   - naming when it was revoked and by whom
  - rune_expired   - naming when it expired
and stamps last_used_at on success.

describe() returns only public facts - never the secret, never the hash.

Persistence is optional: pass a path and state is JSON on disk at that
path (data dirs live outside the repo); pass no path and the registry
is in-memory only.  Only salt+hash are ever written to disk.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from runrit.agentweb import errors

# scrypt parameters (stdlib hashlib.scrypt).  Stored per-record so a
# future parameter bump does not strand older runes.
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SALT_BYTES = 16


def _norm(value):
    """Normalise a timestamp to a string (or None).

    Callers in this house pass ISO-8601 strings; datetime objects are
    accepted too and rendered with isoformat().  Nothing else changes.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _parse(value):
    """Parse an ISO timestamp for comparison, or return None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _is_expired(expires_at, now) -> bool:
    """Expired when expires_at <= now (the sessions precedent in this repo)."""
    if expires_at is None:
        return False
    exp_dt, now_dt = _parse(expires_at), _parse(now)
    if exp_dt is not None and now_dt is not None:
        return exp_dt <= now_dt
    # Fallback for non-ISO strings: lexicographic order matches ISO order.
    return str(expires_at) <= str(now)


def _hash_secret(secret: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_SCRYPT_DKLEN
    )


def _verify_admin_hash(secret, stored):
    """Verify a secret against a warden-service pbkdf2 hash record.

    Format (runrit/admin/service.hash_secret):
    "pbkdf2-sha256$<iterations>$<salt hex>$<dk hex>".
    """
    try:
        algo, iterations_s, salt_hex, dk_hex = stored.split("$")
        if algo != "pbkdf2-sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", secret.encode(), bytes.fromhex(salt_hex),
            int(iterations_s))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


class RuneRegistry:
    """Registry of pass-runes, one record per rune_id.

    Constructor: RuneRegistry(path=None) - `path` (str or PathLike) is
    the optional JSON persistence file, supplied by the caller and
    living outside the repo.  With no path the registry is in-memory.
    """

    def __init__(self, path=None):
        self._path = Path(path) if path is not None else None
        self._runes: dict[str, dict] = {}
        self._seq = 0
        if self._path is not None and self._path.exists():
            self._load()

    # -- persistence -----------------------------------------------------

    def _load(self) -> None:
        data = json.loads(self._path.read_text(encoding="utf-8"))
        self._seq = int(data.get("seq", 0))
        self._runes = {}
        for rec in data.get("runes", []):
            self._runes[rec["rune_id"]] = rec
            # Keep the sequence ahead of every loaded id, even if the
            # stored counter was lost, so ids never collide.
            try:
                n = int(str(rec["rune_id"]).rsplit("-", 1)[1])
                self._seq = max(self._seq, n)
            except (IndexError, ValueError):
                pass

    def _save(self) -> None:
        if self._path is None:
            return
        payload = {"seq": self._seq, "runes": list(self._runes.values())}
        text = json.dumps(payload, indent=2, sort_keys=True)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Write-then-replace so a crash never leaves a torn state file.
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self._path)

    # -- the registry's acts ----------------------------------------------

    def issue(self, seat_id, issued_by, now, expires_at=None):
        """Cut a new pass-rune. Returns (rune_id, secret).

        The secret is shown ONCE - this return value.  Only its scrypt
        hash + salt are kept.  Secret shape: "rr_" + 32 urlsafe chars.
        """
        self._seq += 1
        rune_id = f"rune-{self._seq}"
        # token_urlsafe(24) yields exactly 32 urlsafe characters.
        secret = "rr_" + secrets.token_urlsafe(24)
        salt = secrets.token_bytes(_SALT_BYTES)
        digest = _hash_secret(secret, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
        self._runes[rune_id] = {
            "rune_id": rune_id,
            "seat_id": seat_id,
            "prefix": secret[:8],
            "issued_by": issued_by,
            "born": _norm(now),
            "expires_at": _norm(expires_at),
            "last_used": None,
            # Also kept under the contract's own word for the stamp.
            "last_used_at": None,
            "revoked_at": None,
            "revoked_by": None,
            "salt": salt.hex(),
            "hash": digest.hex(),
            "scrypt_n": _SCRYPT_N,
            "scrypt_r": _SCRYPT_R,
            "scrypt_p": _SCRYPT_P,
        }
        self._save()
        return rune_id, secret

    def verify(self, secret, now):
        """Present a secret; returns the seat_id it was cut for.

        Raises errors.rune_unknown / rune_revoked / rune_expired.
        On success, stamps last_used_at (and last_used) with `now`.
        """
        if not isinstance(secret, str) or not secret:
            raise errors.rune_unknown()
        match = None
        for rec in self._runes.values():
            if "admin_secret_hash" in rec:
                # A rune cut on the human web by the warden service
                # (WS-10) carries its pbkdf2 hash in the same registry
                # record (admin/real_store.put_rune). The agent door
                # verifies it here, so a keeper-cut rune opens the
                # agent door exactly as DESIGN 9.3/10.1 intend.
                if _verify_admin_hash(secret, rec["admin_secret_hash"]):
                    match = rec
                    break
                continue
            salt = bytes.fromhex(rec["salt"])
            digest = _hash_secret(
                secret,
                salt,
                int(rec.get("scrypt_n", _SCRYPT_N)),
                int(rec.get("scrypt_r", _SCRYPT_R)),
                int(rec.get("scrypt_p", _SCRYPT_P)),
            )
            if hmac.compare_digest(digest.hex(), rec["hash"]):
                match = rec
                break
        if match is None:
            raise errors.rune_unknown()
        if match.get("revoked_at") is not None:
            raise errors.rune_revoked(match["revoked_at"], match["revoked_by"])
        if _is_expired(match.get("expires_at"), now):
            raise errors.rune_expired(match["expires_at"])
        stamp = _norm(now)
        match["last_used_at"] = stamp
        match["last_used"] = stamp
        self._save()
        return match["seat_id"]

    def revoke(self, rune_id, revoked_by, now) -> None:
        """Revoke a rune instantly; records who and when. Idempotent in
        effect: re-revoking keeps the first revocation's who/when."""
        rec = self._runes.get(rune_id)
        if rec is None:
            raise errors.rune_unknown()
        if rec.get("revoked_at") is None:
            rec["revoked_at"] = _norm(now)
            rec["revoked_by"] = revoked_by
            self._save()

    def describe(self, rune_id) -> dict:
        """Public facts only: never the secret, never the hash."""
        rec = self._runes.get(rune_id)
        if rec is None:
            raise errors.rune_unknown()
        return {
            "rune_id": rec["rune_id"],
            "seat_id": rec["seat_id"],
            "prefix": rec["prefix"],
            "born": rec["born"],
            "last_used": rec.get("last_used", rec.get("last_used_at")),
            "revoked_at": rec.get("revoked_at"),
            "revoked_by": rec.get("revoked_by"),
        }
