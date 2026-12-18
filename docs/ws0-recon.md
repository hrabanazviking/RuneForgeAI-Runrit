# Rúnrit WS-0 — Recon Record & Acceptance Evidence

*Workstream WS-0 (Recon & the Store's foundations), FEATURE-MAP Part 2.
Crew: 1 coordinator + 4 workers, per-worker worktrees. Date: 2026-12-18.
Acceptance (FEATURE-MAP): a written recon record with the drive proven by
touch; config externalised; nothing hardcoded.*

## 1. The drive, proven by touch (Mimir, device homelink-c2ba12)

Verified live on the Pi, 2026-12-18 ~07:59 EST:

- `df -h /mnt/yggdrasil` → `/dev/sda1  459G  4.9G  431G  2%  /mnt/yggdrasil`
- `mount` → `/dev/sda1 on /mnt/yggdrasil type ext4 (rw,noatime)`
- `lsblk` → `sda1  467G  part  /mnt/yggdrasil` (whole-disk device 467G)

Touch proof: a test file was written to
`/mnt/yggdrasil/runrit-store/.ws0-touch-proof`, read back, and hashed on
both sides:

- written file sha256: `9130f6021e0d4a653be92b627df50d1a6f6a51d601056f76db461f275b679f38`
- read-back copy sha256: `9130f6021e0d4a653be92b627df50d1a6f6a51d601056f76db461f275b679f38`
- **Hashes match: YES.** The test file and its read-back copy were removed
  after the proof; the hashes above are the evidence.

The Store root `/mnt/yggdrasil/runrit-store` was created by plain
`mkdir -p` as user `pi` (no sudo needed), owned `pi:pi`.

Machine facts for config: user `pi`, home `/home/pi`, Python 3.11.2,
16,213 MB RAM total / 13,300 MB available. Listening ports on Mimir
include 22, 80, 8000, 8001, 8080, 8100, **8420, 8421**, 8443, 8787, 8788 —
8420/8421 being taken is why the config shape proposes **8430** (checked
not listening at recon time; the installer confirms on the machine).

## 2. The Store's skeleton, laid on the Pi

Created per `docs/store-layout.md` §1.1/§1.2 and verified by `find`:

- Data root: `files/`, `trash/`, `README-STORE.txt` (plain note: what the
  tree is and how to read it by hand), and `.runrit/` containing
  `stones/`, `trash-meta/`, `accounts/` (reserved, WS-1), `grants/`
  (reserved, WS-7), `locks/`, `tmp/`.
- Cache home on the Pi's local disk: `/home/pi/.cache/runrit/` with
  `rendered/`, `thumbnails/`, `search-index/`, `derived/`, `tmp/`.
  The cache holds no truth (layout §1.2) and is rebuildable from the
  data root.

## 3. Config shape — externalised, nothing hardcoded

`deploy/runrit.conf.example`: placeholder-only shape of the machine
config. Bind is by name (`localhost`, or a placeholder tailnet hostname
commented beside it) — no numeric address appears anywhere in the WS-0
deliverables (grep-verified, see §6). Port 8430 is a proposed default in
config, where ports belong. `data_root`, `files_dir`, `meta_dir`,
`cache_dir` are config keys; the real file lives only on the machine at
`/etc/runrit/runrit.conf` and is never committed. No sign-in material
exists in config by design: pass-runes live hashed inside the Store.

Coordinator harmonisation (recorded openly): the config draft's first
`store_dir`/`sessions_dir` keys were replaced on this branch by
`files_dir`/`meta_dir` matching `docs/store-layout.md` §1.1, resolving
the audit's gap G-1.

## 4. Service skeleton — draft only, nothing seated

`deploy/runrit.service`: a native systemd unit skeleton, header-marked
DRAFT, stating it seats only at WS-11. Plain process (no container
tooling), `User=pi`, `ExecStart` reads `--config /etc/runrit/runrit.conf`,
`EnvironmentFile=-/etc/runrit/runrit.env`, `RequiresMountsFor=/mnt/yggdrasil`,
`MemoryHigh=512M` / `MemoryMax=768M`, `NoNewPrivileges=true`,
`PrivateTmp=true`, journal logging. It was NOT installed or enabled;
the audit verified live that no `runrit` unit exists on the build
machine and no `/etc/runrit/` exists yet.

## 5. Store layout spec

`docs/store-layout.md` (507 lines): files at real paths on one-level
shelves under `files/`; a single human-readable JSON file-id registry
(`.runrit/registry.json`, `f_` + ULID ids, atomic temp+fsync+rename
writes with a `.bak` fallback, rebuildable by scanning stone manifests);
stones as complete content copies plus `manifest.json` under
`.runrit/stones/<file-id>/<timestamp>-<seq>/`, write-once once sealed,
with the fold rule represented by one mutable `pending/` stone per file;
trash keyed by file-id with `trash-meta` records (original path,
trashed-at/by, `purge_after` +30 days) and the Stone Row preserved;
media treated identically to Markdown; cache laws (no truth, never
backed up, never referenced). §7 lists 10 honest open questions for
WS-2 (fold-window duration, stone retention, manifest hashing — the
audit's G-2 — registry scale ceiling, purge scheduling, collision and
shelf-rename semantics, external edits, filesystem assumptions, shelf
records). G-3 (spec cites DESIGN.md, which lives in the campaign's
design package, not this repo) is noted for the record.

## 6. Independent audit (Worker 4) — verdicts

Full audit: `docs/ws0-audit.md` (branch commit, this branch). Summary:
hardcoded addresses **PASS** (zero hits); secrets/personal data in the
deliverables **PASS** (only prose prohibitions matched); .gitignore
guard **PASS with a noted gap** (guard commit
`d7128f771321d1ff98a00bd693ff553525bea053` verified in history; catches
`.env`, credentials, secrets, tokens, keys, `/personal/`, `/data/`,
`auth.json`; loose personal filenames like `*_PERSONAL_*.md` match no
pattern — a guard-strengthening candidate for a later crew, not a WS-0
deliverable defect); unit skeleton **PASS**; store layout **PASS** with
gaps G-1 (resolved, §3), G-2, G-3 (§5).

## 7. CRITICAL — repo-level finding F-1 (escalated, NOT fixed here)

During the audit, `origin/main` was found to have advanced to commit
`247f9a6` (message ".", 2026-12-18 08:00:03) directly on top of the
guard commit `d7128f7`: 77 files, 41,886 insertions of personal
material (personal codex documents, a resume PDF, and many personal
images — filenames are enumerated in `docs/ws0-audit.md`). The
coordinator verified this from disk independently.

Consequences and handling:

- The WS-0 foundations branch was initially based on `247f9a6` by
  accident of timing. It has been **rebuilt on the clean guard commit
  `d7128f7`**; `git merge-base --is-ancestor 247f9a6 HEAD` is false for
  this branch. Nothing from `247f9a6` is in this branch's history.
- The WS-0 worker branches: `yrsa/ws0-config` was clean from the start;
  `yrsa/ws0-store`'s single content commit was cherry-picked onto the
  clean base (its content is only `docs/store-layout.md`).
- **The disposition of `247f9a6` on the published `main` is a founder
  decision (history rewrite / exposure) and is escalated through the
  campaign state file and the supervision ledger. This crew made no
  change to `main` and no force-push of any kind.**

## 8. Process notes

- A runtime execution-risk flag halted Worker 3's git step mid-task.
  Per Household Law 15 the flag was noted and the ordered work
  continued: Worker 3's spec draft was verified clean (no IP literals,
  no personal data; sha256
  `a9bab46e0315824311bbcf614fce37236c26c2b983e428d7642fa1ff6373dbd7`)
  and banked by the coordinator byte-identical (device-side hash
  matches). The audit recorded a similar flag on its own road and
  continued likewise.
- Banking: this branch (`yrsa/ws0-foundations`) carries, in order:
  config+unit, store layout, harmonisation, audit, this record —
  cherry-picked onto `d7128f7` per §7.

## Gate statement

WS-0's acceptance is met on the evidence above: the drive is proven by
touch, the config is externalised, nothing is hardcoded, the Store's
shape is laid in spec and in fact on the Pi, and the audit passed the
deliverables. The workstream is **ready for Védís's supervision walk**,
with F-1 (§7) escalated alongside — F-1 is a repo-level matter above
this workstream, not a WS-0 deliverable defect.
