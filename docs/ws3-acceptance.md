# WS-3 Acceptance — The Hall

*The proof slice's ledger: DESIGN §13's state catalogue, Hall slice only,
each state named with WHERE it is proven — a test in this worktree, a
render branch in a sibling slice, or an honest crew note saying whose
hands it waits in. Plus the two gate-walks written out step by step for
the human who walks them at the gate (FEATURE-MAP WS-3: the Stranger
Walk and the Tired Walk, on the real build, never on screenshots).*

*Scope: §13 also catalogues Editor, Viewer, Share, Login, and Agent-web
states. Those belong to WS-4/5/6/7/1/9 and are out of this slice; only
the Hall states are listed here.*

## 1. The §13 Hall state catalogue — where each state is proven

| # | State (§13 / §5.2) | Where proven | Standing |
|---|---|---|---|
| 1 | **First-run empty** — empty hall: knotwork window, *"The hall is empty. Every saga starts with a single file."*, doors *New Markdown file* / *Upload* | Render branch (front slice, `render.hall_page` with an empty file list) — crew note below | Crew note |
| 2 | **Shelf empty** — a shelf with nothing on it says so and offers the road back | Render branch (front slice: shelf place, empty list) | Crew note |
| 3 | **Search empty** — no hits: names the search, offers *Clear the search* and *New file with this name* | Render branch (front slice: `q` set, zero hits) | Crew note |
| 4 | **Search results** — hits from names **and Markdown bodies**, snippet shown | `test_stranger_walk.py::test_stranger_walk_full` steps 2–3 (body-only word found; still found after rename) | **Proven by test** |
| 5 | **Loading** — skeleton cards, honest and brief | Front/web slices (served-page behaviour; nothing in the in-process WSGI surface exposes a loading state to assert against) | Crew note |
| 6 | **Store unreachable** — the hall says so, offers *Try again*, shows the cache's last-seen hall greyed, labelled *Last seen …* | Web/data slices (needs a store that can fail and a cache to fall back to; the fixture store over a real directory cannot be made "unreachable" through the contract surface) | Crew note |
| 7 | **Trash full** — trashed files listed, restorable, 30-day words (§5.2, §14.4) | `test_stranger_walk.py::test_stranger_walk_full` steps 8–9 (trash lists the file; restore returns it); the 30-day wording itself is a render branch (front slice) | **Proven by test** (behaviour); wording crew note |
| 8 | **Trash empty** — explains the 30 days, offers the road back | `test_stranger_walk.py::test_stranger_walk_full` step 12 (after purge, the file stands in no place — Trash reads empty of it); the empty-state wording is a render branch (front slice) | **Proven by test** (behaviour); wording crew note |
| 9 | **Upload in flight** — slim progress bar per file, with its name | Web/front slices (browser-side progress; the WSGI surface answers only the settled outcome) | Crew note |
| 10 | **Upload failed, per-file** — failures name the file and the cause and offer *Try again*; succeeded files stay succeeded (§5.2, Law 3) | The per-file honesty shape is contract-fixed (`UploadOutcome.name/ok/file_id/reason` in contracts.py) and asserted for the success arm in `test_stranger_walk_full` step 1; the failure arm needs a store that refuses a file — the fixture store's refusal causes are the data slice's, so the failing-outcome assertion lands at integration with theirs | Partial — success arm **proven by test**; failure arm crew note |
| 11 | **Read-only eye** — a Reader-held file wears the eye mark (§5.2, §7.2) | `test_stranger_walk.py::test_stranger_walk_full` step 10 (eye flag in Birk's `/api/files?place=shared` JSON) | **Proven by test** |
| 12 | **Bulk count words** — bulk acts report their count in words when done (§5.2) | The bulk road itself: `test_stranger_walk.py::test_bulk_copies_zip_holds_true_bytes` (the zip holds the true bytes). The count-in-words wording is a render branch (front slice bulk bar) | **Proven by test** (function); wording crew note |
| 13 | **Shared place, grantor + kind marks** — files granted by others, grantor named, grantor's kind (human/agent) shown (§3.2, §3.3) | `test_stranger_walk.py::test_stranger_walk_full` steps 5–6 (human grantor, JSON + rendered page) and `test_agent_grantor_kind_mark` (agent grantor) | **Proven by test** |
| 14 | **Rename keeps identity** — shares and search survive a rename (§3.3) | `test_stranger_walk.py::test_stranger_walk_full` step 3; `test_rename_keeps_the_grant` | **Proven by test** |
| 15 | **Purge gates** — owner/warden only, twice-confirmed, agent hands barred entirely (§14.4, §10.5) | `test_stranger_walk.py::test_stranger_walk_full` steps 11–12; `test_purge_needs_both_confirmations`; `test_agent_cannot_purge_even_its_own_file` | **Proven by test** |
| 16 | **Store meter** — bar **and words**, numbers always from the store (§5.2) | Render branch (front slice, fed by `store.usage()`); the proof slice asserts no number of its own — inventing one would break the state's own law | Crew note |

**Crew notes, gathered.** States 1, 2, 3, 5, 6, 9, and the wording arms
of 7, 8, 10, 12, 16 live in sibling slices (front: `render.py` +
`hall.css`; web: `app.py`; data: `fixture_store.py`). They are not
unproven-by-neglect: they are states whose proof surface is a rendered
branch or a browser behaviour, and the honest place to assert them is
the integration battery, where `render.hall_page` can be driven with
the empty/shelf/search-empty view-models and the served page can be
read whole. The Tired Walk (§3 below) already reaches into the render
layer for everything statically checkable from this worktree.

## 2. The Stranger Walk — script for the human gate-walk

*Walker: a person with a fresh account who has never seen the hall and
is given NO instruction. Observer notes only where they hesitate.
Automated twin: `tests/test_stranger_walk.py::test_stranger_walk_full`.*

1. **Found the hall / sign in** with the fresh account. *Success: they
   are standing in the hall without asking a question.*
2. **Upload** a Markdown file (drag it onto the floor, or via the
   **ᚱ New** menu's *Upload a file*). The file's body contains a word
   that appears in no file name. *Success: a per-file outcome says the
   file landed; it stands in the hall.*
3. **Find it by the body word alone**: type the word into the search
   box. *Success: the file is found — search reached the body, not
   just the name — and a snippet shows the line.*
4. **Rename it** from its ⋮ menu. *Success: the new name stands; the
   file is the same file (step 3's search still finds it).*
5. **Share it** — record a grant to a second fresh account at Reader
   (at the gate, the grant may be recorded through the store; the
   Share dialog itself is WS-7's gate). *Success: no error, no
   instruction needed.*
6. **As the second account**: open *Shared with me*. *Success: the
   file stands there, the grantor is named, and the grantor's kind
   (human/agent) is marked beside the name; the file wears the eye.*
7. **Take a copy** from the ⋮ menu. *Success: the downloaded bytes are
   the file's true bytes — byte-for-byte the uploaded file.*
8. **Move it to Trash** (first account). *Success: it leaves the hall
   and leaves search; it stands in Trash with the 30-day words.*
9. **Restore it** from Trash. *Success: it stands in the hall again,
   same file, same name.*
10. **Purge gates** (observer-led, after the stranger walk proper):
    an agent seat attempts the purge of the trashed file and is
    refused; the owner purges with both confirmations and the file is
    gone from Trash. *Success: the refusal is plain, the file survives
    the agent's attempt, and the owner's twice-confirmed purge is
    final.*

## 3. The Tired Walk — script for the human gate-walk (tablet width)

*Walker: a tired person, one-handed, tablet held at 768–1199 px width,
in bad light. Nothing may be missing at this width — only folded
(§11). Automated twin: `tests/test_tired_walk.py`.*

1. **Open the hall on the tablet.** *Success: the page fits the width
   (viewport set); the rail is 72 px of icons WITH labels beneath —
   no door is icon-only.*
2. **Find a file** using only the thumb hand. *Success: every control
   touched is at least 44 px; the search box is reachable and its
   label is words, not a placeholder.*
3. **Read the doors on a file's menu**: *Take a copy*, *Move to
   Trash* — and in Trash, *Restore*. *Success: each door is present
   as words, verb and object, none hidden behind an unlabelled icon.*
4. **Drive it by keyboard** (or switch control): tab through the
   hall. *Success: every stop shows the violet focus ring (2 px,
   offset, §12); every button announces a name — visible text or an
   aria-label.*
5. **Check the motion setting**: with the device's reduced-motion
   preference on, reload. *Success: pulses and crossfades still; the
   Carving word remains as a steady mark.*
6. **In bad light**, re-read the file list. *Success: names, owners,
   and the eye mark are legible — contrast per §4.1, and no meaning
   rides on colour alone.*

Static proofs behind this script, all in `tests/test_tired_walk.py`:
viewport meta (rendered and served page) · every `<button>` named
(rendered and served page) · the three mode-critical doors present as
words · `hall.css` carries the 768 px and 1200 px breakpoints · a
≥44 px touch-target rule inside the tablet band · a `:focus-visible`
violet ring rule · a `prefers-reduced-motion` block.

## 4. Contract friction found while writing the walk

Named plainly, for the integration table:

1. **No grant-writing method in the contract.** `HallStore` exposes
   `grants_for()` (read) but no way to record a grant, so the walk's
   "grant recorded through the store contract" has no contract name to
   call. `tests/walkkit.py::record_grant` tries the natural spellings
   (`grant`, `add_grant`, `record_grant`, `set_grant`) in the
   protocol's own argument style and fails loudly if none exists.
   Integration should settle one name — ideally in contracts.py, since
   WS-7 will need it too.
2. **`/api/files` JSON key spellings are not in any contract.** The
   semantics are fixed (FileRec fields, the eye mark, the grantor
   mark) but the keys are the web slice's choice. `walkkit` reads the
   contract's field names first, then natural spellings, and its
   failure messages print the entry's real keys so a mismatch is
   diagnosable in one read. A one-paragraph JSON schema in
   contracts.py would retire this whole class of guessing.
3. **The upload envelope is unspecified** — bare list vs.
   `{"outcomes": [...]}`. `walkkit.parse_outcomes` accepts both.
4. **Act form-field names are unspecified** beyond purge's
   `confirm1`/`confirm2`. The walk sends `file_id` throughout, and
   both `new_name` and `name` for rename, so either spelling the web
   slice chose will land.
5. **`render.hall_page`'s view-model shape is the front slice's
   detail.** The Tired Walk hand-builds a dict vm in contracts
   vocabulary (`account`, `files`, `place`, `shelves`,
   `starred_ids`, `grants_index`, `usage`, `query`, `sort`, `view`)
   and falls back to attribute access if the function wants an
   object. If the front slice settles a different vm, this is the
   one test file that will need a matching edit.
6. **`FixtureStore`'s constructor is unspecified** (path? string?
   none?). `walkkit.make_store` tries the natural forms.
7. **No shelf-creation surface exists** in the contracts or the app
   route list (`shelves()` reads, `move_to_shelf` moves, nothing
   makes one), so the `move` act cannot be walked end-to-end by this
   slice: there is no shelf to move a file *to*. The Stranger Walk
   therefore covers star/unstar and copy instead, and shelf creation
   needs a named owner before WS-3's gate — the §5.2 *New shelf*
   door must lead somewhere.
