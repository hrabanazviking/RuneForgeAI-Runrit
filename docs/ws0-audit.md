# WS-0 Audit — Worker 4 (audit & acceptance evidence)

Auditor: WS-0 Worker 4, branch `yrsa/ws0-verify`, worktree `~/src/runrit-wt-verify`
Machine: purplelongship. Date: 2026-12-18.
Method: verified from disk (Household Law 12). Every verdict below quotes the
actual command output it rests on. No other worker's files were modified
(one writer per worktree); fixes are routed through the coordinator.

Deliverables audited:

- `~/src/runrit-wt-config/deploy/runrit.conf.example` — 83 lines, 4,136 bytes,
  branch `yrsa/ws0-config`, commit `5096019` ("WS-0: draft Runrit config shape
  and systemd unit skeleton"), parent `d7128f7` (clean).
- `~/src/runrit-wt-config/deploy/runrit.service` — 42 lines, 1,468 bytes,
  same commit `5096019`.
- `~/src/runrit-wt-store/docs/store-layout.md` — 507 lines, 26,867 bytes,
  branch `yrsa/ws0-store`, commit `8ee6a16` ("WS-0: Store on-disk layout spec").
  NOTE: that branch's parent chain is NOT clean — see Critical Finding F-1.

Execution-risk note (Law 15): one device result during this audit was flagged
by the runtime's execution-risk check. It was the store worktree listing for
Volmarr's own project data on his own machine, inside ordered audit work.
Noted here and the audit continued; no content from it was executed, installed,
or copied into this worktree.

---

## Check 1 — Hardcoded addresses — PASS

Command (over all three deliverable files):

    grep -rnE '([0-9]{1,3}\.){3}[0-9]{1,3}' <files>

Actual output: (no lines) — `grep-exit:1` (no matches).

Every hit judged: there were no hits to judge. No IP literal appears in the
config example, the unit, or the store spec. The config example binds by name
only (`bind_host = localhost`, line 32; a commented
`PLACEHOLDER-TAILNET-HOSTNAME`, line 31) and states the rule in its own text
(line 25: "Use a name, never a numeric address, in any file or in code").
The unit states the same (line 14: "No numeric network addresses appear in
this unit, by house law"). Version-like dotted strings: none present.

## Check 2 — Secrets / personal data in deliverables — PASS (files), with F-1 below

Command:

    grep -rniE 'password|secret|token|api[_-]?key' <files>

Actual output — exactly two hits, both prohibitions in prose, no values:

    docs/store-layout.md:190: tokens or any credential material (never stored in the Store at all),
    docs/store-layout.md:451: 7. **Secrets have no home here.** No credential, token, or grant material

Command (emails):

    grep -rnE '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' <files>

Actual output: (no lines) — `grep-exit:1`.

Names grep (`volmarr|claydon|yrsa|freydis`, case-insensitive): no hits in the
deliverable files. Placeholders judged: `example-keeper`,
`f_01jexample0000000000000000a` — clearly fake / invented, and the store spec
says so itself (line 149: "examples in this document are invented").
The config example carries no sign-in material at all and says why (lines
17-19: pass-runes are kept hashed inside the Store, never in plain form in
any config file).

## Check 3 — .gitignore user-data guard — PASS, with a proven gap (see F-1)

Commit identity: the task named `d7128f77`; on disk the full hash is
`d7128f771321d1ff98a00bd693ff553525bea053` — "Add the house user-data guard
(.gitignore) — no secrets or personal data are ever committed here",
45 lines, `.gitignore` only. It is an ancestor of the verify branch, the
config branch, and the store branch, and of local `main`.

`git check-ignore -v` in the verify worktree — sensitive patterns ARE caught:

    .gitignore:5:.env            .env
    .gitignore:6:.env.*          .env.local
    .gitignore:12:*credential*   credentials.json
    .gitignore:11:*secret*       secret.txt
    .gitignore:13:*token*        token.txt
    .gitignore:7:*.key           foo.key
    .gitignore:8:*.pem           cert.pem
    .gitignore:19:/personal/     personal/x.md
    .gitignore:26:/data/         data/foo.db
    .gitignore:30:stones/        stones/x
    .gitignore:31:cache/         cache/x
    .gitignore:34:config.local.* config.local.toml
    .gitignore:35:runrit.local.toml  runrit.local.toml
    .gitignore:15:auth.json      auth.json

Deliverable files are NOT ignored (both commands produced no output):

    git check-ignore -v deploy/runrit.conf.example deploy/runrit.service  # exit:1
    git check-ignore -v docs/store-layout.md                              # exit:1

Gap (honest): the guard catches secret/credential extensions and named
personal directories, but NOT generic personal filenames — e.g. a file named
`*_PERSONAL_*.md`, a resume PDF, or loose images match no pattern. F-1 is
the proof that this gap is real, not theoretical.

## Check 4 — Unit skeleton sanity — PASS

- DRAFT marking: `runrit.service` line 1: "# DRAFT — Runrit systemd unit
  SKELETON (WS-0 draft, seats at WS-11)"; lines 3-6 state it has NOT been
  installed and must NOT be installed, enabled, or started from the repo
  copy, and that seating needs the house's explicit word for this specific
  service at WS-11. The `[Unit]` Description (line 20) also says DRAFT.
- Docker: no reference to Docker anywhere in the deliverables. The only
  container hit in the grep is the prohibition, `runrit.service` line 9:
  "# - Native plain process only. No container tooling of any kind."
- Config on the machine, not baked values: `ExecStart` (line 29) is
  `/home/pi/runrit/runrit --config /etc/runrit/runrit.conf`;
  `EnvironmentFile=-/etc/runrit/runrit.env` (line 30); header lines 10-14
  state the real config lives on the Pi and the repo copy is only the shape.
  Fences present: `MemoryHigh=512M`, `MemoryMax=768M`, `NoNewPrivileges=true`,
  `PrivateTmp=true`, `RequiresMountsFor=/mnt/yggdrasil`.
- Nothing installed or enabled — verified live on purplelongship:

      $ systemctl status runrit
      Unit runrit.service could not be found.   (exit:4)
      $ ls /etc/systemd/system/runrit* /lib/systemd/system/runrit* ~/.config/systemd/user/runrit*
      No such file or directory (all three)
      $ ls /etc/runrit/
      No such file or directory

  Nothing seats until WS-11: CONFIRMED.
- Observation (not a fail): the skeleton contains `Restart=on-failure` and
  `[Install] WantedBy=multi-user.target`. That is normal skeleton shape for a
  unit that will be seated at WS-11 under explicit approval; it confers no
  present-day persistence because the file was never placed on the system.

## Check 5 — Store-layout sanity — PASS with noted gaps

`docs/store-layout.md` (507 lines) covers every required topic:

- Registry format: section 2 — single JSON `.runrit/registry.json`, rationale
  vs SQLite/JSONL (2.1), file-id format `f_` + Crockford Base32 ULID (2.2),
  full record-field table (2.3), atomic-write / single-writer / .bak /
  rebuild discipline (2.4), rename = one `path` field change (2.5).
- Stones: section 3 — layout and naming `YYYY-MM-DDTHHMMSSZ-NNNN` (3.1),
  complete-copy contents (3.2), manifest field table incl. carver, reason,
  word_delta, predecessor chain (3.3), write-once + fold/pending rule (3.4),
  restore rule that never rewrites history (3.3).
- Trash: section 4 — `trash/<file-id>/` layout, Stone Row untouched (4.1),
  trash-meta record with `purge_after` = trashed_at + 30 days (4.2),
  restore-refuses-on-collision and purge ordering (4.3).
- Cache home: section 1.2 — cache is per-machine configured, lives beside the
  service on local disk, NOT on the data root; "the cache contains no truth"
  and is never backed up or referenced by registry/stones/grants.
- Open questions for WS-2: section 7 — ten numbered, honest questions
  (fold window, stone growth/retention, integrity hashing, registry scale
  ceiling, purge scheduling, collision policy, shelf rename, external edits,
  filesystem assumptions, shelf records). Nothing silently invented.

Gaps / inconsistencies noted honestly (none blocking WS-0 acceptance):

- G-1 Sessions: the config example defines `sessions_dir` under data_root
  (conf.example lines 60-64), but the store tree in section 1.1 has no
  `sessions/` entry and the spec does not say where session state sits
  relative to `.runrit/`. WS-2 should reconcile the two documents.
- G-2 No integrity hash in stone manifests — the spec itself declares this
  as open question Q3; flagged here so it is not lost.
- G-3 The spec grounds itself in "DESIGN.md section 3.2, 3.3, 8" (line 9),
  but no DESIGN.md exists in this repo at the guard commit. The references
  cannot be checked from this repo alone.
- G-4 Cross-doc consistency otherwise good: both documents agree on
  data_root `/mnt/yggdrasil/runrit-store` and on cache-off-the-data-root.
  Those are filesystem paths in an example/spec, not network addresses;
  both documents state the real values are per-machine config.

---

## CRITICAL FINDING F-1 — origin/main polluted after the guard — FAIL (repo level)

This is outside the three deliverable files, found while verifying Check 3,
and it overrides a clean acceptance until the coordinator / Volmarr rule on it.

Evidence, verified from disk after `git fetch origin` in the main clone:

    $ git log --oneline origin/main -3
    247f9a6 .
    d7128f7 Add the house user-data guard (.gitignore) — no secrets or personal data are ever committed here
    03642e3 Initial commit
    $ git merge-base --is-ancestor 247f9a6 origin/main && echo YES   # YES
    $ git merge-base --is-ancestor 247f9a6 main && echo YES          # NO (local main is clean)

Commit `247f9a6` (message ".", dated 2026-12-18 08:00:03 -0500, author line
"Volmarr Wyrd <122174898+hrabanazviking@users.noreply.github.com>") adds
77 files / 41,886 insertions on top of the guard commit, including, by name
from `git show --stat 247f9a6`:

- `VOLMARR_WYRD_PERSONAL_CODEX_REPORT_SEPT-29-2026.md`
- `Volmarr_Wyrd_Public_Resume_public-1.pdf`
- `Complete_Technical_Manual_to_Interacting_With_Volmarr_Wyrd.md`
- dozens of personal images (portraits, logos, manifestos) totalling
  roughly 100 MB in that worktree checkout.

Consequences:

1. The user-data guard (Check 3) is intact in history, but origin/main no
   longer honours its stated purpose: personal material is now IN the remote
   main history, past the guard. The .gitignore gap in Check 3 explains how:
   none of those filenames match a guard pattern, and .gitignore cannot stop
   an explicitly staged file in any case.
2. Branch hygiene: `yrsa/ws0-config` (5096019) is based directly on d7128f7
   and is CLEAN — safe to merge. `yrsa/ws0-store` (8ee6a16) is based on
   247f9a6 because origin/main had already moved when that worktree was
   created; merging it as-is into local main would import the whole 247f9a6
   dump. The store-layout file itself is clean (Checks 1, 2, 5 pass on its
   content); its commit must be lifted onto a clean base (cherry-pick /
   rebase of 8ee6a16 alone onto d7128f7) by its owner / coordinator — this
   auditor did not touch it (one writer per worktree).
3. This audit's verify branch `yrsa/ws0-verify` is based on d7128f7 and is
   CLEAN — it does not contain 247f9a6.
4. Repairing origin/main itself means rewriting published history — an
   irreversible / destructive operation (Law 14). This audit does NOT do it
   and does NOT recommend a method here; it is a decision for Volmarr via
   the coordinator, with the facts above.

---

## Draft acceptance evidence (for the coordinator to lift into the campaign state file)

    WS-0 acceptance evidence — audited 2026-12-18 by Worker 4 (yrsa/ws0-verify)
    - Config example + unit skeleton (yrsa/ws0-config @ 5096019, base d7128f7):
      PASS — no IP literals (grep, 0 hits), no secrets/values, placeholders only;
      unit marked DRAFT, native-only (no container tooling), real config
      referenced at /etc/runrit/runrit.conf on the machine; nothing installed
      or enabled on purplelongship (systemctl status runrit = not found, exit 4;
      no /etc/runrit). Port 8430 proposed, 8420/8421 noted taken on the Pi,
      installer must re-confirm free at WS-11.
    - Store layout spec (yrsa/ws0-store @ 8ee6a16, file content only):
      PASS — registry (single JSON, ULID file-ids, atomic write), stones
      (complete copies, manifest, fold/pending, restore rule), trash
      (30-day, Stone Row preserved), cache (off data root, no truth),
      media, backup properties, and 10 open questions for WS-2 all present.
      Gaps noted: sessions_dir not reconciled with store tree; no manifest
      hash (own Q3); DESIGN.md references not in repo.
    - User-data guard: commit d7128f771321d1ff98a00bd693ff553525bea053 in
      history of main and all WS-0 branches; check-ignore verified for
      .env/credentials/keys/tokens/personal/data/stones/cache/local-config;
      deliverable files are not ignored.
    - BLOCKER for banking: origin/main advanced to 247f9a6 (".") after the
      guard, adding 77 personal files (~100 MB). Do NOT merge yrsa/ws0-store
      as-is (it sits on 247f9a6); cherry-pick/rebase 8ee6a16 onto d7128f7.
      yrsa/ws0-config is clean and bankable. Disposition of 247f9a6 on
      origin/main is Volmarr's decision (history rewrite = Law 14 pause line).
    - Overall WS-0 verdict: deliverables PASS; acceptance CONDITIONAL on the
      F-1 rebase of the store commit and Volmarr's ruling on origin/main.

*End of audit.*
