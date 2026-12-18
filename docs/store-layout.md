# Rúnrit — Store Layout (WS-0)

Status: WS-0 specification for WS-2 (the Carving engine) to build against.
Scope: the on-disk shape of the Store only — directory layout, the file-id
registry, version stones, trash, media, and the local cache. Accounts and
grants are WS-1 / WS-7 territory: this layout reserves their homes and does
not design them.

Design facts this spec is grounded in (DESIGN.md §3.2, §3.3, §8):

- A **File** is a Markdown document or a media file at a *real path* on the
  Pi's external drive, with an unchanging **file-id**, so renames never break
  shares, versions, or agent references.
- A **Version ("stone")** is an immutable snapshot cut at every autosave
  settle, every restore, and every agent write.
- **Shelves are one level deep.** There are no nested shelves.
- **Trash is soft (30 days)** and keeps the Stone Row whole.
- The **local cache lives beside the service on the Pi's local disk, NOT on
  the data root**, and holds nothing that is the truth.
- Data root: `/mnt/yggdrasil/runrit-store` (external drive). Bind address,
  port, data-root, and cache-dir are per-machine configuration, never
  hard-coded in code and never committed to this repo.

Vocabulary used below: *shelf* = a top-level folder under `files/`;
*carver* = the account (human or agent) that cut a stone; *head stone* =
the most recent sealed stone for a file; *pending stone* = the one stone
currently inside the fold window (see §3.4).

---

## 1. Directory trees

### 1.1 Data root (the truth)

```text
/mnt/yggdrasil/runrit-store/
├── files/                              # live Files, at real paths
│   └── <shelf>/                        # exactly ONE level of shelf
│       ├── <name>.md                   # a Markdown File
│       ├── <name>.<ext>                # a media File (png, jpg, pdf, …)
│       └── …                           # no sub-directories below a shelf
├── trash/                              # soft-deleted Files (30 days)
│   └── <file-id>/                      # keyed by file-id: collision-free
│       └── <original-basename>         # the File's content, moved whole
├── .runrit/                            # all Store metadata
│   ├── registry.json                   # the file-id registry (§2)
│   ├── registry.json.bak               # last known-good registry copy (§2.4)
│   ├── stones/                         # the Stone Rows (§3)
│   │   └── <file-id>/                  # one directory per File, forever
│   │       ├── 2026-12-18T125900Z-0001/
│   │       │   ├── content.md          #   content copy (name per §3.2)
│   │       │   └── manifest.json       #   stone manifest (§3.3)
│   │       ├── 2026-12-18T130415Z-0002/
│   │       │   ├── content.md
│   │       │   └── manifest.json
│   │       └── pending/                # at most ONE fold-window stone (§3.4)
│   │           ├── content.md          #   mutable until sealed
│   │           └── manifest.json       #   manifest with "sealed": false
│   ├── trash-meta/                     # one record per trashed File (§4)
│   │   └── <file-id>.json
│   ├── accounts/                       # RESERVED for WS-1 — empty in WS-2;
│   │                                   #   the Store never writes here
│   ├── grants/                         # RESERVED for WS-7 — empty in WS-2;
│   │                                   #   the Store never writes here
│   ├── locks/                          # advisory lock files (registry.lock)
│   └── tmp/                            # staging for atomic writes (§2.4);
│                                       #   same filesystem as its target,
│                                       #   emptied on service start
└── README-STORE.txt                    # plain-text note, written once at
                                        #   Store creation: what this tree
                                        #   is and how to read it by hand
```

Rules that follow from the tree:

1. **No nesting below a shelf.** `files/<shelf>/<file>` is the only live
   shape. A path with two directories under `files/` is invalid and WS-2
   must refuse to create it.
2. **No live File outside `files/`, no stone outside
   `.runrit/stones/<file-id>/`, no trashed File outside `trash/<file-id>/`.**
3. **`.runrit/` is metadata, never content.** Nothing under `.runrit/` is
   ever served as a File, listed on a shelf, or counted as a File.
4. **Shelf names and file names are the user's names**, preserved byte-for-
   byte (subject only to the host filesystem's own rules). Uniqueness is
   per-shelf and case-sensitive-ness follows the host filesystem; WS-2 must
   not silently rename on collision — it reports the collision (see §7).
5. **Empty shelves persist.** Deleting the last File on a shelf does not
   delete the shelf directory; shelf deletion is its own explicit operation.
6. `accounts/` and `grants/` are created empty at Store creation so WS-1 /
   WS-7 find their homes waiting. WS-2 reads nothing from them and writes
   nothing to them.

### 1.2 Local cache (disposable, NOT on the data root)

The cache directory is configured per machine (config / environment, e.g.
`RUNRIT_CACHE_DIR`); it lives beside the service on the Pi's local disk.
An illustrative, non-normative location is `<service-home>/.cache/runrit/`.
No address, path, or machine name from any real deployment belongs in code
or in this document.

```text
<cache-dir>/
├── rendered/           # rendered HTML for .md Files, keyed by
│   └── <file-id>/      #   file-id + head-stone name; stale entries are
│       └── <stone>.html#   simply wrong-cache, deleted freely
├── thumbnails/         # media previews / thumbnails, keyed the same way
│   └── <file-id>/
├── search-index/       # full-text index over live Files (rebuildable)
├── derived/            # any other derived data (word counts, link maps)
└── tmp/                # cache-side scratch; wiped on service start
```

Cache laws:

1. **The cache contains no truth.** Deleting the entire cache tree at any
   time — including mid-run, after stopping the service — loses nothing;
   the service rebuilds it from the data root.
2. **Nothing in the cache is ever backed up, shared, or referenced by a
   file-id record, a stone, or a grant.** References point at the data
   root, never into the cache.
3. Cache keys use file-id + stone name, never paths, so a rename does not
   orphan correctness — at worst it orphans a rebuildable entry.

---

## 2. The file-id registry

### 2.1 Format choice: one JSON file

**Pick: a single JSON document, `.runrit/registry.json`.**
It is human-readable and repairable with plain text tools, which honours
"the file is the truth" — a keeper can read, diff, and hand-fix the
registry on a machine with no Rúnrit code installed. At house scale
(hundreds to low thousands of Files) a whole-file atomic rewrite is cheap,
while SQLite would make the Store's most important map an opaque binary
that needs a driver to inspect, and JSONL cannot express an in-place path
change on rename without becoming a second, reconciling system.

> Note on the repo guard: the repository `.gitignore` excludes `*.db` /
> `*.sqlite*`, `stones/`, and `cache/` because live data never lives in the
> repo. The registry lives only on the data root, so the JSON choice is
> about recoverability there, not about git.

### 2.2 File-ids

- A file-id is generated once, at File creation, by the Store: the string
  `f_` followed by a 26-character Crockford Base32 ULID (time-ordered,
  filename-safe, no ambiguous characters). Example shape only:
  `f_01jexample0000000000000000a` — examples in this document are invented.
- A file-id is **never reused**, even after a File is purged from trash,
  and **never changes** for any reason: not on rename, move, restore,
  trashing, or content change.
- A file-id is a valid single path component (no separators, no dots), so
  it can name the stone directory, trash directory, and trash-meta record
  directly.

### 2.3 Record fields

`registry.json` is one object: a `version` integer (registry schema
version, starting at `1`), and `files`, an object keyed by file-id.

```json
{
  "version": 1,
  "files": {
    "f_01jexample0000000000000000a": {
      "file_id": "f_01jexample0000000000000000a",
      "path": "files/example-shelf/example-note.md",
      "owner": "example-keeper",
      "kind": "markdown",
      "created": "2026-12-18T12:59:00Z",
      "head_stone": "2026-12-18T125900Z-0001",
      "trashed": false
    }
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `file_id` | string | The unchanging id; identical to the key. Stored twice deliberately so a single record is self-describing when copied out. |
| `path` | string | Current path **relative to the data root**, POSIX separators, always under `files/` while live or `trash/<file-id>/…` while trashed. Never absolute, so the whole Store can be re-mounted at a different mount point without rewriting the registry. |
| `owner` | string | The owning **account-id** (WS-1 defines account-ids; the Store treats it as an opaque string). |
| `kind` | string | `markdown` for `.md`; otherwise the media class by extension: `image`, `audio`, `video`, `pdf`, or `other`. Kind is a hint for readers, never a permission. |
| `created` | string | UTC creation time, RFC 3339 / ISO 8601 with `Z`. |
| `head_stone` | string \| null | Name of the most recent **sealed** stone, or `null` for a File created but not yet stoned. A pending (fold-window) stone is never the head. |
| `trashed` | boolean | `true` iff the File is in trash. The full trash record lives in `trash-meta/` (§4); this flag is the fast lookup. |

 Deliberately **not** in the registry: content, sharing/grants (WS-7),
tokens or any credential material (never stored in the Store at all),
rendered output, and per-stone data (that lives in stone manifests).

### 2.4 Update discipline

1. **Single writer.** Only the Rúnrit service writes `registry.json`.
   It serialises all registry mutations through one in-process mutex plus
   an advisory lock file (`.runrit/locks/registry.lock`) so a second
   service instance refuses to start against the same data root.
2. **Atomic write, every time.** Serialize the complete new registry to
   `.runrit/tmp/registry.json.tmp-<pid>`, `fsync` the file, `rename(2)`
   it over `.runrit/registry.json` (atomic on the same filesystem), then
   `fsync` the `.runrit/` directory. A crash therefore leaves either the
   whole old registry or the whole new one — never a torn file.
3. **Last-known-good copy.** Before each rename, the previous
   `registry.json` is copied to `registry.json.bak` by the same
   temp + rename discipline. On start, if `registry.json` fails to parse,
   the service falls back to `.bak`, logs loudly, and rebuilds any missing
   entries by scanning `files/`, `trash/`, and `.runrit/stones/` (every
   stone directory is named by file-id, so the scan can re-derive ids,
   paths, and head stones from manifests — see §6).
4. **Ordering with the filesystem.** For create: write the content file
   first, cut the first stone, *then* commit the registry entry. For
   delete-from-trash (purge): remove the registry entry last, after the
   content and stones are gone. The registry never points at a stone that
   does not exist; it may briefly lag a content file that does exist, and
   the start-up scan reconciles exactly that case.
5. **No partial edits.** No tool — service or human script — ever edits
   `registry.json` in place, appends to it, or holds it open across an
   operation.

### 2.5 Rename and move

- Renaming a File, renaming its shelf, or moving a File to another shelf
  changes **only** the registry `path` field (one atomic registry write)
  and the File's location under `files/`. The file-id, `created`, `owner`,
  `head_stone`, the entire stone directory, and every external reference
  (shares, agent references — WS-7 / API territory) are untouched.
- Implementation order for rename/move: `rename(2)` the content file on
  the same filesystem first, then commit the registry write. If the
  registry write fails, rename the content file back; if the process dies
  between the two, the start-up scan finds a content file whose path
  disagrees with the registry, trusts the **scan for location** (the file
  is the truth), and rewrites `path`.
- A rename never cuts a stone. Stones record content, not names.

---

## 3. Stones (versions)

### 3.1 Layout and naming

- All stones for one File live in `.runrit/stones/<file-id>/`, one
  sub-directory per stone. Trashing, renaming, or moving a File never
  moves or renames its stone directory.
- A **stone name** is its moment, human-readable:
  `YYYY-MM-DDTHHMMSSZ-NNNN` — UTC date, `T`, UTC time to the second, `Z`,
  a hyphen, and a zero-padded 4-digit sequence number that increases
  monotonically per File and disambiguates stones cut within the same
  second. Example: `2026-12-18T125900Z-0001`. Stone names sort
  lexicographically in chronological order per File. The sequence never
  resets and is never reused for that File.
- The next sequence number is derived from the highest existing sealed
  stone name in the directory (scan at write time, under the service's
  single-writer discipline) — there is no separate counter file to lose.

### 3.2 Contents of a stone

```text
.runrit/stones/<file-id>/<stone-name>/
├── content.<ext>     # the content copy
└── manifest.json     # the stone manifest
```

- The content copy is a **complete, standalone copy** of the File's bytes
  at that moment (no diffs, no deltas, no hard-link tricks that a later
  edit could mutate through). Its name is `content.md` for Markdown; for
  media it is `content.` + the File's original extension, lower-cased
  (e.g. `content.png`), so plain tools can open it directly.
- A stone of a zero-byte File is legal: `content.<ext>` is zero bytes and
  `size` is `0`.

### 3.3 Stone manifest

```json
{
  "stone": "2026-12-18T125900Z-0001",
  "file_id": "f_01jexample0000000000000000a",
  "carver": "example-keeper",
  "carver_kind": "human",
  "cut_at": "2026-12-18T12:59:00Z",
  "reason": "settle",
  "size": 1234,
  "word_delta": 17,
  "predecessor": "2026-12-18T125500Z-0000",
  "sealed": true
}
```

| Field | Meaning |
|---|---|
| `stone` | This stone's name; identical to its directory name. |
| `file_id` | The File it belongs to; identical to its parent directory name. |
| `carver` | Account-id of the carver (opaque to the Store; WS-1 territory). |
| `carver_kind` | `human` or `agent`. |
| `cut_at` | UTC time the snapshot was taken, RFC 3339 with `Z`. The stone name is derived from this time plus the sequence. |
| `reason` | Why the stone was cut: `settle` (autosave settle), `restore` (a restore itself cuts a stone of the pre-restore head — see below), `agent-write`, `create`, or `manual`. WS-2 may extend this list only by adding values, never by redefining these. |
| `size` | Content size in bytes. |
| `word_delta` | Signed change in word count versus the predecessor, for Markdown; `null` when unknown or not meaningful (all media, binary, or a first stone with no predecessor convention — a first stone reports its full word count for Markdown, `null` for media). Never guessed. |
| `predecessor` | Name of the previous sealed stone, or `null` for the first stone. This makes the Stone Row a linked list readable without the registry. |
| `sealed` | `true` for every stone in a named stone directory. `false` only inside `pending/` (§3.4). |

**Restore rule, on disk:** restoring stone *S* does not rewrite history.
The service first cuts a new stone (reason `restore`) whose content is the
**pre-restore** head content, then copies *S*'s content over the live
File, then — at the next settle — the restored content is itself stoned
by the normal settle rule. No existing stone is modified in either step.

### 3.4 Immutability and the fold rule

1. **Write-once.** Once a stone directory exists under its final name, no
   file inside it is ever created, modified, truncated, or deleted by any
   operation except a whole-File purge from trash (§4.3). Stones are
   written by the same staging discipline as the registry: build the stone
   completely under `.runrit/tmp/`, `fsync`, then `rename(2)` the whole
   directory into `.runrit/stones/<file-id>/`. A stone is therefore never
   observable half-written.
2. **The fold rule's on-disk consequence.** Settles that occur within the
   fold window do **not** each cut a stone. Instead, the service keeps at
   most one **pending stone** per File at
   `.runrit/stones/<file-id>/pending/`:
   - The first settle inside a new window creates `pending/` (content +
     manifest with `sealed: false`, `reason: "settle"`, `predecessor` =
     current head stone).
   - Each further settle inside the same window **replaces the pending
     stone's content in place** and updates its manifest's `cut_at`,
     `size`, and `word_delta` (word-delta always computed against the
     sealed predecessor, never against the previous pending content).
     This in-place replacement is the *only* exception to write-once,
     and it applies only while `sealed` is `false`.
   - When the window closes, the service seals the pending stone:
     it assigns the final stone name from the pending manifest's last
     `cut_at` and the next sequence number, sets `sealed: true`, and
     atomically renames `pending/` to that name, then updates the
     registry `head_stone` in one atomic registry write.
   - A restore, an agent write, or an explicit manual stone **seals any
     pending stone first** (under its own name), then cuts its own stone —
     fold never swallows a restore or an agent write.
   - If the service dies with a `pending/` present, on start it seals it
     as-is (content and last `cut_at` preserved) before serving writes.
     Pending content is never silently discarded.
3. The fold window's duration is a WS-2 policy value, not a layout fact;
   the layout only guarantees the pending-stone representation above
   (see §7, Q1).

---

## 4. Trash

### 4.1 Layout

- Trashing a File moves its content, whole, to
  `trash/<file-id>/<original-basename>` and writes
  `.runrit/trash-meta/<file-id>.json`. Keying the trash directory by
  file-id means two Files with the same name from different shelves can
  be trashed simultaneously with no collision and no renaming.
- **The Stone Row is not moved, copied, or touched.** Stones stay in
  `.runrit/stones/<file-id>/` for the whole trash period, so a restore
  brings back the File *with its full history*, and even an unrestored
  File's history remains readable by hand.
- The registry entry is kept, with `path` updated to the trash location
  and `trashed: true`. A trashed File is never deleted from the registry
  until purge.

### 4.2 Trash metadata

```json
{
  "file_id": "f_01jexample0000000000000000a",
  "original_path": "files/example-shelf/example-note.md",
  "trashed_at": "2026-12-18T13:10:00Z",
  "trashed_by": "example-keeper",
  "purge_after": "2027-01-17T13:10:00Z",
  "head_stone_at_trash": "2026-12-18T125900Z-0001"
}
```

| Field | Meaning |
|---|---|
| `file_id` | The trashed File's id; identical to the record's filename. |
| `original_path` | Path relative to the data root at the moment of trashing — the restore destination. |
| `trashed_at` | UTC time of trashing, RFC 3339 with `Z`. |
| `trashed_by` | Account-id of whoever trashed it (opaque; WS-1). |
| `purge_after` | `trashed_at` + 30 days. The earliest moment a purge may run; stored explicitly so the deadline survives policy changes. |
| `head_stone_at_trash` | Head stone at trashing time, so a restore (or a human inspecting by hand) can verify the Stone Row is intact before restoring. |

### 4.3 Restore and purge

- **Restore:** refuse if `original_path` is now occupied (report the
  collision; never overwrite and never silently rename — §7, Q6). On a
  clean restore: seal any pending stone (there should be none while
  trashed; if one exists, seal it first), move the content back to
  `original_path`, delete the trash-meta record, and commit one atomic
  registry write restoring `path` and setting `trashed: false`. The
  stone directory is untouched throughout.
- **Writes to a trashed File are refused.** Trashing seals any pending
  stone first, using the normal sealing step in §3.4.
- **Purge** (only at or after `purge_after`, by an explicit purge run —
  the layout does not specify who schedules it, §7 Q5): delete
  `trash/<file-id>/`, delete `.runrit/stones/<file-id>/` whole, delete
  the trash-meta record, and remove the registry entry last. Purge is
  the only operation in the Store that destroys stones. Note the house
  rule that pictures are never deleted by agents on their own initiative:
  purge of a File is a product operation the *user of the hall* invokes
  through the 30-day trash lifecycle defined in the design, not an
  agent housekeeping decision.

---

## 5. Media files

- Media Files get **exactly the same treatment** as Markdown: a real path
  on a shelf under `files/`, a registry entry (`kind` set from the
  extension class), a file-id, stones with complete content copies and
  manifests (`word_delta: null`), trash and restore by the same rules.
- There is no separate media tree, media registry, or media stone format.
- The true-aspect rule (never stretch or squash an image in display) is a
  UI/presentation rule. It imposes **no** layout requirement: the Store
  keeps the original bytes untouched and records no display geometry.

---

## 6. Backup and safety properties this layout buys

1. **The file is the truth.** Every live File is a complete, ordinary
   file at a human-meaningful path. If the Rúnrit service, its registry,
   and its cache all died at once, a keeper with only a file browser
   still has every document and every picture, under its real name, on
   its real shelf.
2. **History survives the app too.** Every stone is a complete standalone
   copy plus a small JSON manifest, and manifests chain by
   `predecessor`, so the Stone Row of any File can be walked, read, and
   restored by hand or by a future tool that knows nothing of this
   service.
3. **The registry is rebuildable, not load-bearing.** Because stone
   directories are named by file-id and manifests carry `file_id`,
   `cut_at`, and `predecessor`, a lost or corrupt registry can be
   reconstructed by scanning `files/`, `trash/`, and
   `.runrit/stones/` (§2.4.3). The registry is an index, not the data.
4. **Plain-tool backup works.** The whole data root can be copied with
   ordinary file-copy / sync tools and restored by copying it back; there
   is no database to dump, no WAL to checkpoint, and no state outside
   the tree except the disposable cache. Relative registry paths mean a
   backup restored at a different mount point still resolves.
5. **Crashes leave whole things.** Atomic rename discipline for the
   registry and for stone directories (§2.4, §3.4) means an interruption
   leaves the old whole version or the new whole version — never a
   half-written registry or a half-copied stone.
6. **Accidents are reversible for 30 days, history included** (§4), and
   renames — the classic reference-breaker — are reduced to one field
   changing (§2.5).
7. **Secrets have no home here.** No credential, token, or grant material
   is stored anywhere in this layout, so a backup of the Store is a
   backup of documents and history only.

---

## 7. Open questions for WS-2 (honest, not silently invented)

1. **Fold window:** what duration, and is it per-File or global? Does an
   explicit save / blur / share action close the window early? The
   layout supports any answer via `pending/`, but the policy is WS-2's.
2. **Stone growth:** stones are complete copies. For large media Files
   edited often, does WS-2 need a size budget, a per-File stone-count or
   age retention policy, or content-addressed de-duplication of identical
   stone contents? Any retention policy must say whether it may ever
   break the `predecessor` chain, and how a manifest records a pruned
   predecessor. Not decided here.
3. **Integrity hashing:** manifests carry no content hash in this spec.
   Should WS-2 add one (and which algorithm) for corruption detection in
   stones and for verifying restores, accepting the CPU cost on large
   media?
4. **Registry scale ceiling:** at what File count does the single-JSON
   registry's whole-file rewrite stop being cheap enough, and what is
   the migration path (e.g. sharded per-shelf JSON) that preserves the
   atomic-write and plain-text properties? A threshold should be named
   before it is hit.
5. **Purge scheduling:** who runs purge at `purge_after` — the service on
   start, a periodic in-service sweep, or only an explicit command? The
   layout stores the deadline; the trigger is WS-2 / operations policy.
6. **Collision policy details:** restore-onto-occupied-path and
   rename-onto-existing-name are specified as "refuse and report" here.
   Does the product want a keeper-facing resolution flow (restore under
   a new name, creating a *new* file-id or reusing the old one)? Reusing
   the old id is assumed above; confirm.
7. **Shelf rename semantics:** is renaming a shelf a registry-only path
   update for every File under it (assumed here, §2.5), and is it one
   atomic registry write for the whole shelf? What if the rename is
   interrupted mid-directory-move?
8. **Concurrent external edits:** Files are real files; a keeper may edit
   one with an outside editor while the service runs. Does WS-2 watch
   the tree and cut an `agent-write`-like stone for external changes,
   treat the registry head as stale, or declare outside edits
   unsupported? The layout permits detection (size/mtime vs. head stone)
   but no behaviour is specified here.
9. **Filesystem assumptions:** this spec assumes a POSIX-style filesystem
   with atomic same-directory rename and `fsync` semantics (the external
   drive's verified home). Behaviour on filesystems without those
   guarantees (e.g. some network mounts) is unspecified and should be
   ruled out or handled explicitly by WS-2.
10. **Empty-shelf and shelf-deletion records:** shelves have no registry
    record in this spec (they are pure directories). If WS-1 / WS-7 need
    shelf-level owners or grants, a shelf record format must be designed
    then; none is invented here.

---

*End of WS-0 Store layout specification.*
