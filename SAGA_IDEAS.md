# Sága's repository improvement ideas

Sága | RuneForgeAI Research Skald

Cumulative daily proposals for this repository only. Source pins indicate the reviewed historical revision where recorded, not the current implementation. These are proposed changes and checks, not evidence that tests ran or changes were made. Empty lists mean no qualifying proposal in that review.


## 2026-12-18

Historical source pin not recorded in surviving report.

1. deploy/runrit.service: separate example deployment paths from updateable packaging defaults; verify alternate-home installation in a fixture.
2. deploy/runrit.service: make service dependencies visible in a preflight report; check missing config and valid synthetic config independently.
3. deploy/runrit.conf.example: include configuration units in generated help; compare parsed example values against documentation defaults.
4. docs/store-layout.md file-id registry: specify durable rename semantics; validate a synthetic backup restore preserves registry references.
5. docs/store-layout.md versions: define order on tied timestamps; check rendering of two same-clock revisions.
6. docs/store-layout.md trash: add a dry-run restore plan to the documented contract; check conflict outcomes without mutating fixtures.
7. docs/store-layout.md media: include media reference counts in a slow audit command; verify a reference shared by two notes survives one deletion.
8. docs/store-layout.md backup: write an independent restore manifest check; compare relative paths and content digests in a fictional store.
9. docs/ws4-contracts.md WS-2 seam: pin a minimal interface contract fixture that both mock and eventual engine can pass.
10. docs/ws4-contracts.md Power Walk: record initial/final expected editor state against stable fixture IDs so rehearsals are comparable.


## 2026-12-19

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. In runrit/cache.py:FileCache._read_entry, treat decoded metadata that is not an object as a cache miss so a damaged local index does not block opening the document; check a valid JSON array and scalar alongside a normal entry.
2. In FileCache.check_freshness separate missing source from temporary read failure, so callers can keep the cached copy while clearly reporting its age; check FileNotFoundError separately from an injected I/O error.
3. In FileCache.background_check report a terminal missing state once or use a bounded retry schedule, rather than waiting forever without a result; check with a fake clock and cancel event.
4. In runrit/config.py:load_config validate that cookie_secure is a TOML boolean, rather than coercing a quoted value by truthiness; verify real true and false and a clear error for a string.
5. In Config.__post_init__, make the validation for listening port and session duration shared by direct callers and TOML loading; check invalid ranges yield field-specific errors before initialization.
6. At runrit/__main__.py main, test help and unknown-command exit codes from an installed copy so shell callers get a predictable contract.
7. At main(argv), add table-driven dispatch checks for leading global flags and no-arg use; keep output and return code snapshots distinct.
8. At __init__.py, make public import guarantees explicit so existing users know which names are stable; verify in a fresh interpreter fixture without invoking application actions.


## 2026-12-20

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. runrit/config.py load_config: resolve relative data and cache paths under one documented base instead of varying with service launch directory; load the same fixture from two temporary working directories.
2. runrit/config.py load_config: translate numeric conversion errors into ConfigError carrying the specific key so setup diagnostics are consistent; pass a nonnumeric quoted port and a malformed lockout duration.
3. runrit/cache.py FileCache._read_entry: verify the decoded metadata file_id matches the requested ID, distinguishing a mismatched sidecar from a hash failure; swap sidecars between same-byte documents.
4. runrit/cache.py FileCache.put: hash the payload once and reuse that digest across the sidecar and return record to avoid redundant hashing when additional fields are introduced; instrument a test digest helper and compare returned metadata.
5. runrit/cache.py FileCache.__init__: separate creating the journal directory from opening a read-only cache view so inspection need not create state; verify the proposed read-only path against a nonexisting cache fixture.


## 2026-12-21

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. runrit/config.py load_config: provide an explicitly invoked validation mode that returns a resolved config summary without binding, initializing or editing data; verify it leaves a nonexistent configured data root absent.
2. runrit/config.py _REQUIRED_KEYS and Config: derive a schema inventory of required, defaulted and computed settings from one declaration, so sample configuration can be checked mechanically; compare the inventory with a fixture missing an optional key.
3. runrit/config.py files_dir and meta_dir: extract a named layout value consumed by config and store, reducing divergent duplicated path conventions; verify consumer equality on relative and absolute synthetic roots.


## 2026-12-22

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. runrit/app.py _compile: validate placeholder names and require a path-capture placeholder to be terminal when registering a route; a mistaken route declaration becomes a startup error rather than silently discarding later segments; check valid and malformed static patterns.
2. runrit/app.py _match: define trailing slash equivalence in a route test table rather than relying on whichever consumer constructs URLs; exercise root, one-segment, and nested capture routes.
3. runrit/app.py _run_wsgi: represent the status and response-header capture as a named response object instead of a mutable ad hoc dictionary; verify correct handling of a generator yielding multiple chunks.
4. runrit/app.py _run_wsgi: add an explicit contract check for applications that fail to call start_response, avoiding a misleading default success; use a fake WSGI iterator that returns only bytes.
5. runrit/app.py _proxy_agent: isolate a typed transport-result adapter from HTTP response serialization; fixture timeout, ordinary 200, and 404 to ensure the original status survives correctly.
6. runrit/app.py _wsgi_environ: inject an error sink rather than binding tests to process stderr; confirm an offline stub records diagnostics without sending them to a visitor.
7. runrit/app.py build_server: extract a shared session-resolution object for the hall and admin adapters, allowing both to agree on the same account lookup; use an expired and a valid synthetic session.
8. runrit/app.py _run_wsgi: test that a fake response iterator's close method runs exactly once when iteration stops with an exception, preventing leaked temporary resources.


## 2026-12-23

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. runrit/stones.py StoneStore._next_id: allocate from a monotonic persisted identity or exclusive reservation rather than counting existing cards; use a temporary row with a missing middle card, and assert a new ID cannot collide with a surviving one.
2. runrit/stones.py StoneStore.read: support explicit corruption status when bytes disagree with their card's stored digest/size, so a damaged snapshot is never offered as a verified historical version. Test by substituting harmless corrupted fixture bytes.
3. runrit/stones.py StoneStore.cut: attach the fold operation to an injectable clock with a nonnegative elapsed-window check; wall-clock rollback should not cause indefinite folding. Test a simulated clock jumping backwards.
4. runrit/stones.py StoneStore.cut and _save_card: define an atomic publication protocol for the content/card pair including interruption recovery, not just each file individually. Test a simulated write failure between the two publications, including a folded version.
5. runrit/stones.py Stone.from_dict: include a version field or a typed schema validation step to distinguish malformed card metadata from older valid metadata. Test representative backward-compatible and incomplete synthetic cards.
6. runrit/stones.py StoneStore.list_stones: offer an integrity-audit view that records individual unreadable cards separately rather than making the whole historical row unavailable; leave normal strict operations intact. Use a three-card fixture with one unreadable metadata file.


## 2026-12-24

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. In _proxy_agent, apply the same no-body behavior for HEAD to its 502 branch as to its normal branch, if HEAD support is introduced at the public server; test an inert handler with a failed internal connection without starting a server.
2. In build_server, add a composite shutdown method for the public and internal agent server lifecycles, ensuring closed public service cannot leave the internal listener running; test fake server shutdown and close calls in order.
3. In build_server, when public listener construction fails after the internal listener starts, explicitly close the already-created internal server before re-raising; test simulated address-in-use using fake constructor objects.
4. In _run_wsgi, document and enforce how repeated start_response invocations with exc_info are processed before publishing headers, avoiding a partly initialized captured response; use an offline WSGI fixture emulating an application error replacement.
5. In build_server, avoid swallowing ImportError from inside an optional route module after import begins, distinguishing genuinely missing module from a broken installed dependency; verify both failure classes with stub loaders.
6. In Handler._dispatch, keep form parsing scoped to form-bearing request routes rather than decoding every JSON and upload body before forwarding, reducing unnecessary transient copies; compare synthetic JSON, form, and raw payload routing against inert destinations.
7. In _proxy_agent, make timeout duration injectable independently of the fixed transport label so slow internal-response tests need not actually wait; use a fake connection factory that records the configured timeout.


## 2026-12-25

Default branch `main` at [`167bc0f7b8f1`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/167bc0f7b8f192d22e75c82262a715ce853055a2); active.

1. runrit/store.py Store._load_registry: validate the stored schema version and that each outer registry ID matches the saved record ID before replacing in-memory records, so unsupported migration states receive a clear diagnostic; test mismatching IDs and unknown version in disposable JSON fixtures.
2. runrit/store.py FileRecord.from_dict: preserve dataclass defaults for omitted optional fields rather than explicitly constructing None for them; test a minimal historical registry record and round-trip the result.
3. runrit/store.py Store.rename: stage a replacement record rather than mutate the live record before the filesystem operation; test an injected failed rename and verify the original path and kind remain recorded.
4. runrit/store.py Store.restore_from_trash: check for an occupied destination before moving bytes back, with an explicit conflict state for the caller to resolve; test trashing one temporary file then creating another at its former path.
5. runrit/store.py Store.create: distinguish an existing unregistered on-disk file from a genuinely free path and propose adoption rather than replacement; test a temporary unregistered document and preserve its bytes.
6. runrit/store.py atomic_write: remove an abandoned temporary sibling on a failed write or replace without removing the prior document; inject each failure into a harmless file fixture.
7. runrit/store.py Store.get and list_files: return independent metadata records (or immutable views), making changes go through lifecycle methods rather than incidental caller mutation; compare repeated reads after editing a synthetic returned record.
8. runrit/store.py kind_for: move extension mapping into a table-driven classification test with uppercase and extensionless names, preserving intentional "other" fallback during new media support.


## 2026-12-26

Default branch `main` at [`7811a1b29ee7`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/7811a1b29ee729b7053491a7c31c186500c22c3f); active.

1. In tests/test_store.py extend the new restore-conflict test to reopen the Store after refusal, proving both original trash identity and newer living entry persist across process reconstruction; compare hashes and registry IDs before and after reopen.
2. In restore_from_trash, stage the metadata transition until the filesystem move succeeds, so an ordinary move I/O failure cannot expose an in-memory record as living while its content remains in Trash; inject a controlled failed move in a temporary fixture.
3. In Store.register_existing, check the filesystem kind independently from extension-derived presentation kind and record actionable unsupported object diagnostics; test an ordinary file and a directory with the same filename suffix.
4. In FileRecord.from_dict, explicitly validate loaded registry version and required fields rather than allowing absent fields to become None through dictionary defaults; test a minimal old record and unsupported schema revision.
5. In Store.rename, separate record update from successful move completion by forming a proposed destination descriptor, so callers can recover the unchanged identity metadata after a controlled filesystem failure; compare original record and reopened registry following an injected failed move.
6. In atomic_write, explicitly clean up staging files on a failed write or replacement while preserving the existing target, reducing accumulation after storage errors; check a synthetic temporary directory with injected I/O failure.
7. In Store.list_files, offer an explicitly sorted path/identity view for reproducible pagination without changing the registry representation; test multiple creation orders with equivalent records.
8. In Store.restore_from_trash, add an idempotent repeated-success regression assertion with unchanged hashes and no additional registry mutation after the first successful restore; use the existing conflict-then-retry test fixture.


## 2026-12-27

Default branch `main` at [`a5a4f60fe4e2`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/a5a4f60fe4e2b38470cd86ba106f7ef9e8e8e6be); active.

1. In media/alttext.py display_alt, define a strict string contract for nonempty alt text rather than returning a caller's non-string object under a string return annotation; check empty, valid and numeric mock metadata.
2. In media/alttext.py mend, distinguish explicit removal of an existing description from an accidental all-whitespace edit in the user-facing audit contract; check a clear action and an untouched draft separately.
3. In media/layout.py _format_duration, explicitly require finite nonnegative duration before converting to integer display; test zero, fractional, infinity and NaN input with consistent diagnostic behavior.
4. In media/layout.py _format_size, define whether fractional bytes are admissible instead of silently rounding, and use an integer byte path for large exact counts; verify 0, 1024, fractional and binary64 boundary values.
5. In media/layout.py fit_box/fill_box, document unavoidable integer-pixel aspect error for extremely thin source images and add maximum one-pixel rounding fixtures, distinguishing rounding from accidental stretching.
6. In media/probe.py _wav, provide a provenance field distinguishing complete declared data size from truncated byte-limited duration estimation; check a valid short audio fixture versus one incomplete data chunk.
7. In media/probe.py _jpeg, preserve discovered dimension and probe completeness as different observations rather than letting a front-header-only fixture be described identically to a complete image; check a known-good small image and a deliberately truncated ordinary file.
8. In sharing/copy.py expired_link_words, provide an explicit timezone-aware display or documented timezone label so time of expiry is interpretable by remote recipients; compare equivalent instants in two offset representations.

## 2026-12-28

Default branch `main` at [`b42c8b6ff607`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/b42c8b6ff607f925338e580531d973d547aa8e68); active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: Read-only static source/proposal review at pinned head; cumulative SAGA_IDEAS.md checked; no execution.

1. In runrit/cache.py FileCache.write_journal/read_journal, bind metadata and content to a durable generation/digest and detect crash between two writes rather than pairing new bytes with old sidecar; inject failure before sidecar replace and verify recovery remains explicitly incomplete.
2. In runrit/cache.py FileCache.clear_journal, distinguish missing file and failed deletion in an explicit receipt so callers cannot claim journal cleanup when a permission error occurred; simulate each case with inert filesystem fixtures.
3. In runrit/cache.py FileCache.journal_file_ids, sort returned IDs and distinguish incomplete sidecar-only entries from recoverable pairs; test shuffled synthetic entries with one missing binary.
4. In runrit/cache.py FileCache.check_freshness, clarify whether same hash but newer stone ID is current for content and stale for provenance; return both indicators and test equal bytes with two distinct stone identities.
5. In runrit/cache.py FileCache.background_check, expose observer failure separately when on_newer itself raises; use stub callback failure and verify caller can observe termination instead of a daemon silently dying.
6. In runrit/cache.py FileCache.put and _read_entry, constrain file IDs to canonical safe storage names at cache boundary to prevent a malformed caller's path from escaping the cache; validate slash, dot traversal and legitimate generated ID in disposable fixtures.

Limitations: No tests run, no edits. Limited to inspected files and no padding to ten.

## 2026-12-29

Default branch `main` at [`936d3881c038`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/936d3881c0386a181aca002722a94db883d68da0); active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: runrit/stones.py, runrit/config.py, runrit/errors.py.

1. runrit/stones.py StoneStore.cut: remove the unused read of previous stone bytes in the fold branch after confirming its digest validation role is preserved separately, cutting needless file I/O; compare folded hashes and instrument reads on synthetic stone rows.
2. runrit/stones.py StoneStore._word_delta: add a bounded fallback or explicit unavailable delta for huge highly repetitive documents where SequenceMatcher with autojunk disabled is expensive; check exact small edits and an artificial repetitive large file with a time budget.
3. runrit/stones.py StoneStore.restore: hold an appropriate common Store/StoneStore transaction lock across guard, live write and new stone so concurrent carving cannot silently interleave; test a controlled barrier in an isolated store with a synthetic writer.
4. runrit/stones.py StoneStore.name_stone: distinguish pinned stone content identity from mutable display metadata by adding a rename-only receipt, making the audit semantics clear; test name change preserves digest and byte identity.
5. runrit/stones.py StoneStore.cut: match folding by stable carver identity rather than presentation name when an identity exists, retaining name/kind in display records; test two fictional accounts with equivalent display labels and a renamed one.
6. runrit/errors.py RunritError: add an independent golden contract for all public codes (including recovery_required) so duplicate identifiers cannot mask maintenance states; check exported codes and serialized remedies in a small fixture.
7. runrit/config.py Config.__post_init__: reject cache_dir equal to files_dir or metadata directory before initialization rather than risk cache and canonical storage overlapping; exercise isolated equal and distinct paths.

Limitations: Static proposal-only; no execution or changes. Limited to inspected source and compared cumulative ledger; no padding.


## 2026-12-30

Default branch `main` at [`3581eac7bc77`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/3581eac7bc77a1a7c141d0348560299f052bb513); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: Static pinned-source review of runrit/media/probe.py; README and cumulative dated SAGA_IDEAS.md compared including December 29. No execution. Second sample: runrit/media/alttext.py, runrit/media/layout.py. Compared prior ledger for these symbols.

1. **runrit/media/probe.py _boxes** — Refuse child boxes extending beyond parent boundary even if remaining bytes exist in the file.
   - Payoff: Keep parser hierarchy honest on malformed container.
   - Check: Synthetic nested box whose declared size crosses parent.
2. **runrit/media/probe.py _mp4** — Check mvhd payload length for selected version before unpack and classify unsupported versions.
   - Payoff: Return consistent ProbeError rather than struct exception.
   - Check: Truncated v1 and unknown-version fake boxes.
3. **runrit/media/probe.py _mp4** — Label fallback dimensions from a non-video track independently from verified video-track dimensions.
   - Payoff: Avoid unqualified dimension metadata.
   - Check: Fixture with only non-video track header.
4. **runrit/media/probe.py _mp3** — Count only complete frame bytes or mark an incomplete tail, not a full frame inferred solely from header.
   - Payoff: More accurate duration for truncated input.
   - Check: Toy header and partial frame compared with complete frame.
5. **runrit/media/probe.py _mp3** — Compute duration per frame using its own sample rate, or reject incompatible mixed-stream rates.
   - Payoff: Avoid dividing mixed samples by first stream rate.
   - Check: Synthetic two valid frames with different sample-rate headers.
6. **runrit/media/probe.py probe_file** — Define bounded metadata reading strategy with explicit incomplete status for formats requiring later offsets; avoid unconditional whole-file read.
   - Payoff: Lower memory load for large media.
   - Check: Sparse synthetic file with late MP4 metadata and configured cap.
7. **runrit/media/alttext.py can_mend** — Return false for malformed unhashable role values rather than leaking set-membership TypeError; retain defined role ladder.
   - Payoff: Stable authorization predicate for ordinary malformed metadata.
   - Check: List, dict and valid rune-keeper fixture.
8. **runrit/media/alttext.py Holder.__post_init__** — Require meaningful nonempty display name or explicit unknown label for audit records.
   - Payoff: Avoid anonymous-looking mends despite valid role.
   - Check: Synthetic blank and valid holder labels.
9. **runrit/media/layout.py viewer_bar** — Use explicit unknown media kind instead of pretending missing kind is Picture.
   - Payoff: Truthful viewer label.
   - Check: Empty kind and actual picture fixture.
10. **runrit/media/layout.py viewer_bar** — Distinguish one unavailable dimension from no dimensions and optionally surface partial metadata.
   - Payoff: Improve diagnosis of limited probe results.
   - Check: Width only versus both null or both present.

Coverage note: Ten qualifying proposals; bounded sample, no execution.



## 2026-12-31

Default branch `main` at [`5dcc2ff3a035`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/5dcc2ff3a035bb736bbc64fd3f7fce82149cb6f5); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: bounded pinned-source sample and cumulative idea-ledger comparison. No execution.

1. **runrit/store.py Store.rename** — Sync both source and destination directory boundaries for cross-directory moves under tested supported durability semantics.
   - Payoff: Durable rename survives a crash on the supported filesystem.
   - Check: Inject sync failure and compare documented recovery; test same-directory versus cross-directory moves.
2. **runrit/store.py Store.read_with_hash** — Expose an optional bounded streaming hash-only accessor for callers needing identity but not document bytes.
   - Payoff: Avoid unnecessary whole-file memory allocation for large media.
   - Check: Compare incremental digest against read_with_hash on empty and large generated fixtures.
3. **runrit/store.py Store.list_files** — Offer immutable snapshot descriptors to library-browser callers instead of mutable live registry objects.
   - Payoff: Keeps listing state consistent during subsequent renames.
   - Check: Capture list then rename in isolated fixture; verify old snapshot remains unchanged.
4. **runrit/sharing/copy.py ROLE_GLOSSES** — Generate a cross-check between the displayed role glosses and the implemented role contract, without changing authorization.
   - Payoff: Avoid misleading reader/steward help as permissions evolve.
   - Check: Compare each named role's ordinary advertised actions against a fixture capability matrix.
5. **runrit/media/layout.py fit_box/fill_box** — Add property tests for containment in fit and coverage in fill across odd and prime source/view dimensions.
   - Payoff: Catches off-by-one regressions independently of aspect-error tests.
   - Check: Enumerate bounded positive dimension tuples and verify every edge obeys containment or coverage.
6. **runrit/media/layout.py viewer_bar** — Introduce a typed internal viewer metadata structure while preserving the legacy dictionary adapter's field names.
   - Payoff: Reduces confusion between displayed dimensions and raw duration/size fields.
   - Check: Round-trip representative media records and compare existing serialized keys.

Coverage note: 6 qualifying public proposals; bounded sample, no code changes or tests executed.


## 2027-01-01

Default branch `main` at [`e4aa36f21df8`](https://github.com/hrabanazviking/RuneForgeAI-Runrit/tree/e4aa36f21df8cffdaf8a36269cdbb19c5ed8a263); public, active.

Proposal-only review by Sága | RuneForgeAI Research Skald. Scope: bounded pinned-source sample and cumulative idea-ledger comparison. No execution.

1. **runrit/cache.py FileCache.background_check** — Report deletion to observers: Handle a missing-store state distinctly from the next revision and let the observer react without rewriting cached text.
   - Payoff: Preserve offline drafts when a document disappears.
   - Check: Mock store deletion then verify one explicit notification..
2. **runrit/cache.py FileCache.background_check** — Coalesce duplicate observers: Maintain one watcher per file with explicit subscriber lifetime rather than a daemon per viewer.
   - Payoff: Reduce redundant store reads with multiple editor tabs.
   - Check: Register two observers; count polling reads and cancel each independently..
3. **runrit/cache.py FileCache.check_freshness** — Differentiate transient read errors: Return a distinct inaccessible state for transport/I/O failure instead of calling all exceptions missing.
   - Payoff: More honest reconnect status.
   - Check: Missing file, timeout and valid fixture..
4. **runrit/config.py load_config** — Diagnose configuration I/O failure: Convert ordinary file permission errors to ConfigError naming only configuration path and cause class.
   - Payoff: Actionable startup failure.
   - Check: Mock open permission error and malformed TOML..
5. **runrit/cache.py FileCache.background_check** — Validate poll interval: Require a finite positive interval with documented lower limit before starting a thread.
   - Payoff: Avoid accidental spin polling.
   - Check: Zero, negative, NaN and standard interval fixtures..
6. **runrit/stones.py StoneStore.cut** — Make first-stone word delta explicit: Record whether the baseline is empty by design versus a previous stone, without changing word-delta values.
   - Payoff: New file history remains interpretable.
   - Check: Compare first cut and later cut from empty content..
7. **runrit/stones.py StoneStore.cut** — Expose fold outcome: Return an optional operation receipt marking new stone versus folded settle, preserving the existing Stone return adapter.
   - Payoff: Clients can update history without another listing request.
   - Check: Two saves inside and outside fixed window..
8. **runrit/stones.py StoneStore.restore** — Preserve explicit restore source ID: Add machine-readable source-stone identity to restore-created card rather than depend on note narration.
   - Payoff: Stronger history lineage and independent undo explanation.
   - Check: Restore an earlier fictional card and inspect new source binding..
9. **runrit/stones.py StoneStore.name_stone** — Validate display-name boundary: Specify length and empty-name behavior for a user-controlled display name before saving metadata.
   - Payoff: Avoid UI truncation ambiguity.
   - Check: Empty, whitespace, Unicode and long labels..
10. **runrit/errors.py TwoCarvers.as_dict** — Add machine-readable next-step category: Expose optional recovery action enum separately from translated prose remedy, preserving existing keys.
   - Payoff: Agents can branch without parsing human text.
   - Check: Compare serialized conflict and ordinary error fixtures..

Coverage note: 10 qualifying public proposals; bounded sample, no code changes or tests executed.
