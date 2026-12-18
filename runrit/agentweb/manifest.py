"""The self-describing manifest of the agent web (DESIGN 10.2).

The hall describes itself: a machine-readable description of every
operation on the agent surface, its door, its inputs, its outputs, its
errors, and the vocabulary of roles, powers, reaches, deeds, account
kinds and error codes -- versioned, so an agent can pin to the manifest
it was taught. An agent should be able to learn this hall from the
manifest alone, the way a person learns it from the screens; the
manifest is the agent's hall tour.

The vocabulary sections are built FROM vocab.py's constants and the
error list is built by CALLING errors.py's constructors, so the
manifest can never drift from the code's own words.
"""
from __future__ import annotations

from . import errors, vocab

MANIFEST_VERSION = "1"
APP_NAME = "R\u00fanrit"


def _error_vocabulary() -> list[dict]:
    """Every error code of the surface, with its HTTP status.

    Derived by calling errors.py's constructors with sample arguments
    (the arguments shape the message, never the code or the status), so
    no error-code string is duplicated here.
    """
    sample_errors = [
        errors.rune_unknown(),
        errors.rune_revoked("2000-01-01T00:00:00Z", "sample-keeper"),
        errors.rune_expired("2000-01-01T00:00:00Z"),
        errors.seat_closed("sample-seat"),
        errors.scope_denied("sample-scope", "sample-keeper"),
        errors.stone_stale("sample-base-stone", "sample-current-stone"),
        errors.file_not_found("sample-file"),
        errors.stone_not_found("sample-file", "sample-stone"),
        errors.bad_request("sample-request"),
    ]
    return [{"code": err.code, "http_status": err.http_status}
            for err in sample_errors]


def _codes(*sample_errors) -> list[str]:
    """The codes of already-constructed sample errors (no literals)."""
    return [err.code for err in sample_errors]


def _auth_errors() -> list[str]:
    """Errors every authenticated door can refuse with."""
    return _codes(
        errors.rune_unknown(),
        errors.rune_revoked("2000-01-01T00:00:00Z", "sample-keeper"),
        errors.rune_expired("2000-01-01T00:00:00Z"),
        errors.seat_closed("sample-seat"),
    )


def _field(name, type_, required, location, description=""):
    return {"name": name, "type": type_, "required": required,
            "location": location, "description": description}


def _out(name, type_, description=""):
    return {"name": name, "type": type_, "description": description}


def _bearer():
    return _field("Authorization", "string", True, "header",
                  "Bearer pass-rune: 'Authorization: Bearer <pass-rune>'. "
                  "An agent authenticates with a pass-rune cut for its "
                  "seat, never with a password and never through the "
                  "human login form.")


def _file_id():
    return _field("file_id", "string", True, "path",
                  "The file's unchanging id in the Store.")


def _operations(error_vocab) -> list[dict]:
    by_code = {entry["code"]: entry for entry in error_vocab}
    # Local aliases built from the derived vocabulary, not literals
    # duplicated from errors.py: every code below is looked up from a
    # constructor call via _auth_errors()/_codes().
    scope = _codes(errors.scope_denied("sample", "sample-keeper"))
    bad = _codes(errors.bad_request("sample"))
    no_file = _codes(errors.file_not_found("sample-file"))
    no_stone = _codes(errors.stone_not_found("sample-file", "sample-stone"))
    stale = _codes(errors.stone_stale("sample-base", "sample-current"))
    auth = _auth_errors()
    file_obj = "object (file: file_id, name, shelf, kind, owner_id, owner_kind, created_at, modified_at, size, stone_count, current_stone)"
    stone_obj = "object (stone: stone_id, file_id, carver_id, carver_kind, carved_at, size, content_hash, words_added, words_removed, note)"
    holders_obj = "array of objects (holder_id, holder_kind, role; the owner is listed first)"
    return [
        {
            "name": "manifest",
            "description": "Read this manifest: the hall describing itself. No authentication is needed at this door. An agent can learn the whole agent surface -- every operation, its inputs, outputs and errors, and the vocabulary of roles and states -- from this document alone.",
            "door": {"method": "GET", "path": "/agent/manifest"},
            "inputs": [],
            "outputs": [
                _out("manifest_version", "string", "Version of this manifest; pin to the version you were taught."),
                _out("app", "string", "The name of the hall."),
                _out("description", "string", "A plain-words description of the surface."),
                _out("vocabulary", "object", "Roles, role_powers, seat_powers, reaches, deed_kinds, account kinds and error codes with their HTTP statuses."),
                _out("operations", "array", "One entry per operation on the agent surface, including this one."),
            ],
            "errors": [],
        },
        {
            "name": "session",
            "description": "Open a session: describe the calling agent seat -- its identity, its powers and its reach -- so an agent can learn what it may do before it tries.",
            "door": {"method": "POST", "path": "/agent/session"},
            "inputs": [_bearer()],
            "outputs": [
                _out("seat", "object", "The seat description: seat_id, name, keeper and kind."),
                _out("powers", "array of string", "The seat's powers, drawn from vocabulary seat_powers."),
                _out("reach", "string", "The seat's reach, drawn from vocabulary reaches."),
            ],
            "errors": list(auth),
        },
        {
            "name": "list_files",
            "description": "List the Store as this seat may see it: shelves, files, kinds, sizes, stone-counts and the caller's role on each. Only files the seat may read (files it owns, files within a store-wide reach, or files granted to it with read) are listed. The listing is paged, and the page size is named in the response.",
            "door": {"method": "GET", "path": "/agent/files"},
            "inputs": [
                _bearer(),
                _field("page", "integer", False, "query", "Page number, starting at 1. Defaults to 1."),
                _field("page_size", "integer", False, "query", "Files per page. Defaults to 50."),
            ],
            "outputs": [
                _out("files", "array of " + file_obj, "The files on this page."),
                _out("page", "integer", "The page returned."),
                _out("page_size", "integer", "The page size used."),
                _out("total", "integer", "The total number of files visible to this seat."),
            ],
            "errors": auth + scope + bad,
        },
        {
            "name": "read_file",
            "description": "Read a file: its raw content (the truth, exactly as stored), with the current stone's name and a content hash. Media files return the media content in the same field. Content travels base64-encoded in content_b64 so JSON never mangles a byte.",
            "door": {"method": "GET", "path": "/agent/files/<file_id>"},
            "inputs": [_bearer(), _file_id()],
            "outputs": [
                _out("file", file_obj, "The file entry."),
                _out("stone", stone_obj, "The current stone."),
                _out("content_b64", "string", "The file's raw content, base64-encoded."),
                _out("content_hash", "string", "The sha256 hex hash of the content."),
            ],
            "errors": auth + scope + no_file + bad,
        },
        {
            "name": "read_stone",
            "description": "Read one named stone of a file: that version's content, exactly as it was carved, with the stone's name and content hash. Ask for it at the read_file door by naming the stone in the stone query field.",
            "door": {"method": "GET", "path": "/agent/files/<file_id>"},
            "inputs": [
                _bearer(), _file_id(),
                _field("stone", "string", True, "query", "The stone_id to read, as the stone query field on the read_file door: ?stone=<stone_id>."),
            ],
            "outputs": [
                _out("file", file_obj, "The file entry."),
                _out("stone", stone_obj, "The named stone."),
                _out("content_b64", "string", "That stone's raw content, base64-encoded."),
                _out("content_hash", "string", "The sha256 hex hash of that stone's content."),
            ],
            "errors": auth + scope + no_file + no_stone + bad,
        },
        {
            "name": "list_stones",
            "description": "List a file's Stone Row: every stone (version) of the file, newest first, each with its carver's name and kind, its time, and its change in words.",
            "door": {"method": "GET", "path": "/agent/files/<file_id>/stones"},
            "inputs": [_bearer(), _file_id()],
            "outputs": [
                _out("file_id", "string", "The file whose Stone Row this is."),
                _out("stones", "array of " + stone_obj, "The stones, newest first."),
            ],
            "errors": auth + scope + no_file + bad,
        },
        {
            "name": "carve",
            "description": "Carve (write) new content into a file, cutting a new stone. Precondition law (DESIGN 10.4): a carving must name the base stone it is based on -- the stone the carver saw, in the base_stone field. If the living file has moved since that base stone, the carving is refused with the stone_stale error, which carries the current stone's name; re-read the file, re-base the carving on the current stone, and try again. A carving with no base stone and not marked unconditional is refused as a bad_request naming this remedy. A carving may be made unconditional only where the seat's powers include the carve-unconditional power (see vocabulary seat_powers); an unconditional carving's response names the displaced_stone it displaced. No carving ever silently overwrites another carver's words. A successful carving returns the new stone's name, so work can chain on named states.",
            "door": {"method": "POST", "path": "/agent/files/<file_id>/carve"},
            "inputs": [
                _bearer(), _file_id(),
                _field("content", "string", True, "body", "The new content, as utf-8 text, at the door; the operation itself takes the content as bytes."),
                _field("base_stone", "string", False, "body", "The stone_id this carving is based on (the base stone). Required unless unconditional is true."),
                _field("unconditional", "boolean", False, "body", "Carve without naming a base stone. Defaults to false. Allowed only with the carve-unconditional seat power."),
            ],
            "outputs": [
                _out("file", file_obj, "The file entry after the carving."),
                _out("stone", stone_obj, "The new stone cut by this carving."),
                _out("displaced_stone", "string or null", "For an unconditional carving, the stone_id it displaced; otherwise null."),
            ],
            "errors": auth + scope + no_file + stale + bad,
        },
        {
            "name": "restore_stone",
            "description": "Restore a stone: make a named past stone's content the living file again. Restoring is additive, never destructive -- the current content first becomes a stone of its own, then the chosen stone's content becomes the living file as a new stone, whose name the response returns.",
            "door": {"method": "POST", "path": "/agent/files/<file_id>/restore"},
            "inputs": [
                _bearer(), _file_id(),
                _field("stone", "string", True, "body", "The stone_id to restore."),
            ],
            "outputs": [
                _out("file", file_obj, "The file entry after the restore."),
                _out("stone", stone_obj, "The new stone cut by the restore."),
            ],
            "errors": auth + scope + no_file + no_stone + bad,
        },
        {
            "name": "share",
            "description": "Share a file with a named account (human or agent alike) at a role drawn from vocabulary roles. Requires the seat's share power and a role on the file that carries share (steward, or the owner). The response names the resulting holders.",
            "door": {"method": "POST", "path": "/agent/files/<file_id>/share"},
            "inputs": [
                _bearer(), _file_id(),
                _field("holder_id", "string", True, "body", "The account id of the new holder."),
                _field("holder_kind", "string", True, "body", "The holder's account kind, drawn from vocabulary account_kinds."),
                _field("role", "string", True, "body", "The role to grant, drawn from vocabulary roles."),
            ],
            "outputs": [
                _out("file", file_obj, "The file entry."),
                _out("holders", holders_obj, "Every holder of the file after the grant, owner first."),
            ],
            "errors": auth + scope + no_file + bad,
        },
        {
            "name": "revoke_share",
            "description": "Revoke a share: withdraw one named holder's grant on a file. The response names the resulting holders.",
            "door": {"method": "POST", "path": "/agent/files/<file_id>/revoke-share"},
            "inputs": [
                _bearer(), _file_id(),
                _field("holder_id", "string", True, "body", "The account id whose grant is withdrawn."),
            ],
            "outputs": [
                _out("file", file_obj, "The file entry."),
                _out("holders", holders_obj, "Every holder of the file after the revocation, owner first."),
            ],
            "errors": auth + scope + no_file + bad,
        },
        {
            "name": "take_copy",
            "description": "Take a copy: download the file's true bytes (the .md, or the media file) as a download stream at this door. The operation hands the door the file entry, the current stone and the raw bytes to stream.",
            "door": {"method": "GET", "path": "/agent/files/<file_id>/copy"},
            "inputs": [_bearer(), _file_id()],
            "outputs": [
                _out("file", file_obj, "The file entry (returned to the door, which streams the bytes)."),
                _out("stone", stone_obj, "The current stone (returned to the door)."),
                _out("content", "bytes (download stream)", "The file's true bytes, streamed as a download."),
            ],
            "errors": auth + scope + no_file + bad,
        },
    ]


def get_manifest() -> dict:
    """Return the hall's self-description as a JSON-serialisable dict."""
    error_vocab = _error_vocabulary()
    return {
        "manifest_version": MANIFEST_VERSION,
        "app": APP_NAME,
        "description": (
            "The agent web of " + APP_NAME + ", the house Markdown hall: "
            "a token-guarded surface where an agent seat, authenticating "
            "with a pass-rune (Authorization: Bearer <pass-rune>), can "
            "list the Store, read files and their version stones, carve "
            "(write) with named base-stone preconditions, restore stones, "
            "share and revoke shares, and take copies. Every response is "
            "JSON-shaped state with named fields -- never HTML. Every "
            "refusal is the fixed error shape, naming its code, a sentence "
            "for the log, and the remedy where one exists. An agent acts "
            "only within its seat's scope and powers, and everything it "
            "does is recorded under its own name. This manifest is the "
            "agent's hall tour: the whole surface can be learned from "
            "it alone."
        ),
        "authentication": {
            "scheme": "bearer",
            "header": "Authorization",
            "description": "Send 'Authorization: Bearer <pass-rune>' on every request except GET /agent/manifest. A pass-rune is cut for a seat by its keeper on the human web; it is shown once. A wrong, revoked or expired rune is refused with a machine-readable reason and its remedy.",
        },
        "error_shape": {
            "description": "Every refusal is JSON of this shape; the HTTP status is the one named beside the code in vocabulary errors.",
            "fields": [
                _out("code", "string", "The error code, drawn from vocabulary errors."),
                _out("message", "string", "A sentence for the log saying what happened."),
                _out("remedy", "string or null", "The road onward, where one exists."),
            ],
            "wire_shape": {"error": {"code": "<code>", "message": "<message>", "remedy": "<remedy or null>"}},
        },
        "vocabulary": {
            "roles": list(vocab.ROLES),
            "role_powers": {role: sorted(powers) for role, powers in vocab.ROLE_POWERS.items()},
            "owner_powers": sorted(vocab.OWNER_POWERS),
            "seat_powers": list(vocab.SEAT_POWERS),
            "reaches": list(vocab.REACHES),
            "deed_kinds": list(vocab.DEED_KINDS),
            "account_kinds": [vocab.KIND_HUMAN, vocab.KIND_AGENT],
            "errors": error_vocab,
        },
        "operations": _operations(error_vocab),
    }
