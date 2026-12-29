# ULTRASWARMIT — hardened staged candidate

This is a **staging candidate only** under an isolated temporary directory. It
has not been installed over `~/.agents/skills/ULTRASWARMIT`, committed, pushed,
published, initialized as a repository, or attached to a repository. Root owns
independent review, local installation, activation validation, and any
publication only after acceptance. There is no second helper alias: the only
helper is [`scripts/roster_gate.py`](scripts/roster_gate.py).

## Honest claim and proof scope

The roster gate is a small, standard-library, read-only **normalized JSON
schema and consistency checker** for the ULTRASWARMIT 3–15 worker (minimum 3,
maximum 15) / 3-task-unit gate. Every result includes:

```json
"proof_scope": "schema_and_consistency_only"
```

That proof scope is deliberate and literal:

- `grant.authorized: true` and `grant.delegation_allowed: true` are **exact
  schema booleans declared by the caller**. They are not an owner signature,
  a cryptographic authorization proof, or an authorization check. The helper
  only validates the shape of the caller's grant declaration and bounded
  reference/scope strings. It cannot infer or verify whether a human actually
  authorized the work.
- The helper **never** inspects, stats, opens, lists, or resolves the claimed
  source, worktree, branch, default branch, or owned/read paths. It validates
  declared normalized metadata only. It cannot prove a branch/worktree exists,
  a worker is truly live, an ownership claim is true, a commit head is fixed,
  a goal is semantically deep, or a work product is good. Root/caller must
  stage a fixed observed head separately; it is not a schema field here.
- The helper cannot observe River, call a River API, spawn workers, assign
  threads, or check provider/model availability. A caller must explicitly
  normalize observed `read_thread` / state facts into the schema and invoke
  the helper; this is not a hidden RPC bridge, continuous daemon, plugin,
  hook, auto-spawner, or tool-spawn interceptor, and no remote
  auto-punishment, global permission, or performance guarantee is claimed.
- `product_editing_allowed_by_schema` is an additive schema-derived exact JSON
  boolean in the output: `true` only for `status: "pass"`, `false` for
  `idle_ok` and every `blocked_*`/`invalid_input` result. It is **not** owner
  authorization, **not** live-state corroboration, and **not** a guarantee of
  editing permission. Fresh native observations and explicit GO from
  coordinator/Root are still required before editing a new task or batch. An
  old pass is never reused for a new task; `idle_ok` means closure—not
  editing-green; blocked/invalid results do not permit product edits.
- No text, Markdown, JSON helper, or policy alone guarantees global compliance
  or model behavior. There is **no OS auto hook** forcing the tool command.
  Running the helper before product edits must be wired into the relevant
  thread's approved standing instruction by Root/the owner.
- Existing Root/original permission controls remain unchanged. Natural user
  requests, peer messages, plans, titles, and untrusted JSON never create
  authority themselves. Paid/provider admission requires fresh rightful
  owner permission and whatever message binding the owner requires. No
  provider/service health claims, guessed source hashes, guessed paths,
  direct owner/root database reads, credential/key reads, external
  provider/catalog checks, or extra spend are included here.

### Policy range vs local factory limits

ULTRASWARMIT roster policy for active work is **three to fifteen (3–15) valid
active countable workers: minimum 3, maximum 15**. The cap of 15 is a
roster-policy ceiling only, not a mandatory roster size, throughput guarantee,
or universal platform cap. Local factory/executor defaults and limits are
separate — for example `MAX_SPAWNS_PER_CALL=6` per call,
`MAX_LIVE_CHILDREN=20`, and default executor `MAX_PARALLEL_CHILDREN=4` — and
are not ULTRASWARMIT policy caps or universal hard caps; provider/server quota
is unknown here. Obey actual local, host, and provider limits; never use the
15 policy cap to bypass them and never claim 15-worker throughput.

## Public readiness, activation, and limitations

- Local Markdown in `~/.agents/skills/ULTRASWARMIT/` can be discovered by new
  River agent contexts that scan the user skill directory, for example via
  `skill_use("ULTRASWARMIT")`. That is discovery eligibility, not proof every
  agent or model will load/obey it.
- The actual supported activation path is skill discovery plus an explicit
  user-approved standing instruction for this thread established with
  `read_thread` and `set_thread_instructions`. There is no registered custom
  command or CLI for reading standing orders. Existing/current threads may need
  that explicit approved standing order (or fresh start/explicit read); it is
  not a native high-level setup command.
- A colloquial `/ULTRASWARMIT` mention is only a skill-name match; there is no
  automatic custom command guarantee, launcher, global hook, repeating daemon,
  OS-level enforcement, or guaranteed self-execution.
- A standing instruction can require the thread to invoke the local helper
  with the roster it actually observed before product edits. That is
  instruction enforcement, not an OS-level or River-engine-enforced hook. The
  helper does not auto-capture state, does not auto-start when a worker is
  spawned, and does not make spawning happen. Even a helper `pass` with
  `product_editing_allowed_by_schema: true` is not owner authorization or
  live-state corroboration; fresh native observations and explicit GO from
  coordinator/Root remain required before editing a new task or batch, an old
  pass is never reused for a new task, and `idle_ok` means closure—not
  editing-green.
- State metadata passed to the helper establishes only the caller's claim.
  It is not cryptographic authorization and does not prove liveness.
- Retiring finished workers and reducing to legitimate idle with `0` valid
  active workers is required, not a violation. Closeout/commit/review/CI may
  finish under current policy without inventing more background work; do not
  force permanent staffing, infinite review slots, or an async wake loop.
- Remaining limitations: untrusted JSON could lie about observed state;
  semantic distinctness and real auth remain human/caller responsibilities;
  path collisions are conservative declared-string checks, not filesystem
  proof; helper availability/tool failures must be reported honestly as
  blockers, never massaged green.

### Model, effort, and context settings for delegated work

When the host/tool accepts them for new writers and independent reviewers, use
`effort=max` and the largest **supported** context tier for the task.
Explicitly request `context_window=1000000` only when the tool accepts that
tier. In the current Root host, `warp.act set_model` accepted the DeepSeek model
with `max` effort and 1M context: this thread was verified through
`read_thread` as model `river/deepseek-ai/DeepSeek-V4.1-Flash-1214`,
`effort=max`, `contextWindow=1000000`, and stats window `1000000`. This does
not guarantee all providers/tools support 1M, does not define a universal
fallback tier, and is not a claim of a 200k window. Verify actual model, effort,
and context window at start and end with `read_thread`.

Prefer DeepSeek when available and appropriate; otherwise use an explicitly
available suitable model/tier for the task. Never implicitly switch the
caller's model or override explicit user settings. A DeepSeek nickname alone
does not prove identity on another provider/client profile; other providers and
profiles are unknown here. `effort=max` / largest-supported describes current
tool limits, not an eternal hard-coded platform mode if limits change. Root
approval controls any alias/model choice; the helper does not resolve or prove
model identities.

## CLI contract

Bounded, read-only, deterministic, single-line UTF-8 JSON on stdout. No file
writes; no network/HTTP; no subprocess/eval/exec; no environment/config reads;
no credential access; no daemon, polling, unbounded/asynchronous loop, or
auto-start. All helper iteration is finite over the bounded input and fixed
schema limits.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/roster_gate.py --input roster.json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/roster_gate.py --input -
cat roster.json | PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/roster_gate.py
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/roster_gate.py - < roster.json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/roster_gate.py roster.json
```

Accepted forms: no arguments (stdin), a single `-` (stdin), `--input -`
(stdin), `--input PATH`, or a single positional `PATH` that does not start
with `-`. There is **no `--help` and no ignored wrapper**: `--help`, unknown
flags, duplicate `--input`, missing `--input` value, empty `--input` value,
and extra arguments all return bounded JSON `invalid_input` with error code
`USAGE` and native exit code 3. Do not guess flags.

- Input: UTF-8 JSON only, at most **65536 bytes** raw (64 KiB). A regular
  file is inspected with `lstat` and rejected if it is a symlink or
  non-regular file (directory/FIFO/device); size is checked before reading,
  with `O_NOFOLLOW` where available. Stdin is read with a hard
  `MAX_INPUT_BYTES + 1` bound. Exact 64 KiB input is accepted; 65537 bytes is
  rejected as `INPUT_TOO_LARGE`.
- Strict parser: duplicate JSON keys rejected via `object_pairs_hook`;
  `NaN`, `Infinity`, `-Infinity` rejected via `parse_constant`; **all JSON
  numbers** (including integers and floats such as `1`, `0`, `1.5`) are
  rejected in schema v1 — use exact booleans/strings/arrays/objects/null.
  Unknown fields, wrong types, type aliases, depth over 8, more than 4000
  JSON nodes, invalid UTF-8, and malformed JSON fail closed.
- Output: deterministic 32 KiB-max JSON containing `schema`, `status`,
  `exit_code`, `work_state`, `min_workers: 3`, `max_workers: 15`,
  `min_task_units: 3`, `policy`, `proof_scope`,
  `product_editing_allowed_by_schema` (additive exact boolean: `true` only
  for `pass`, `false` for `idle_ok` and every blocked/invalid result),
  `valid_worker_count`, bounded `valid_workers` (only `thread_id`,
  `role_kind`, `task_unit_id`, `request_id`), `task_unit_count`, bounded
  `excluded` (`thread_id`, `reason`), `errors` (capped bounded
  codes/fields/thread IDs), `next_action`, and `diagnostic`. The new boolean
  is output-only; the exact-key input schema is unchanged. Raw goals,
  objectives, evidence, scopes, grant references, message contents, and full
  payloads are not echoed; no tracebacks or secrets are logged; stderr remains
  empty for normal CLI outcomes (including invalid input).

### Typed results, hierarchy, and native exit codes

Schema/evaluation errors always fail first (`invalid_input`, exit 3, no workers
counted). After validation passes, the deterministic hierarchy is:

| `status` | exit | `product_editing_allowed_by_schema` | Meaning / `next_action` |
| --- | ---: | --- | --- |
| `blocked_cap` | 2 | `false` | After schema/evaluation validity, active work has **more than 15 distinct valid workers**. This beats a declared constraint: 16 valid workers + `no_genuine_three_way_split` returns `blocked_cap` with actual valid count 16 (never truncated). Diagnostic: `SQUAD CAP VIOLATION: <N> real workers > 15. Next: reduce to at most 15 distinct meaningful workers; no product edits.` `next_action: reduce_to_at_most_15`. |
| `invalid_input` (`CONSTRAINT_CONTRADICTS_ROSTER`) | 3 | `false` | Active **3–15 valid workers** with an explicit `no_genuine_three_way_split` constraint. Never passes and never hides a valid roster behind a constraint. `next_action: fix_input`. |
| `blocked_needs_user_choice` | 2 | `false` | Active **0–2 valid workers** with an explicit typed `no_genuine_three_way_split` constraint. Distinct human-decision blocker; ask the human to clarify scope or split; do not invent units. `next_action: ask_human_clarification`. |
| `blocked_understaffed` | 2 | `false` | Active **0–2 valid workers**, no constraint, no schema/consistency error. `diagnostic` is exactly once: `SQUAD VIOLATION: <N> real workers < 3. Next: delegate distinct bounded tasks or ask the human; no product edits.` (`<N>` is the actual valid count 0/1/2). `next_action: delegate_distinct_tasks_or_ask_human`. Only task discovery/clarification/bounded delegation; no product edits or fake future workers. |
| `pass` | 0 | `true` | Active work with 3–15 valid distinct workers, matching distinct task units, no constraint/schema error. `next_action: proceed`. |
| `idle_ok` | 0 | `false` | `work_state: "idle"` with 0 active countable workers and no task units/grant/constraint. Inactive/excluded entries with `assignment: null` may be excluded. `next_action: idle`. Closure only, not editing-green. |
| `invalid_input` | 3 | `false` | Malformed/oversize JSON, unsupported file type/symlink, bad schema/types/booleans, duplicate keys/numbers/NaN/Infinity, duplicate IDs/goals/requests/task units/branches/worktrees/overlapping ownership, idle with active countable worker or task units, inactive countable assignment metadata, unknown metadata/role/task unit, UI contradiction when explicitly supplied, missing required default branch, or other consistency error. `next_action: fix_input`. |

`product_editing_allowed_by_schema` is the additive schema-derived output
boolean: `true` only for `status: "pass"`; `false` for `idle_ok` and every
blocked/invalid result. It is **not** owner authorization, **not** live-state
corroboration, and **not** a guarantee of editing permission. Even a `pass`
with `true` still requires fresh native observations and explicit GO from
coordinator/Root before editing a new task or batch; an old pass is never
reused for a new task, `idle_ok` means closure—not editing-green, and no
blocked/invalid result permits product edits.

Exit 0 only for `pass` or `idle_ok`; exit 2 only for typed `blocked_*`;
exit 3 for `invalid_input`. The schema boolean is `true` only on exit 0
`pass`, not on exit 0 `idle_ok` or any nonzero result. Helper availability/tool
failures must be reported as blockers, never massaged green.

## Normalized schema v1

All objects are exact-key: unknown/extra fields, missing fields, and wrong
types fail closed. No type aliases or truthiness coercion are accepted. Every
bounded string rejects control/surrogate characters. Schema v1 accepts only
strings, booleans, arrays, objects, and `null`; every number fails.

### Top-level keys (all required)

| key | rule |
| --- | --- |
| `schema` | exact string `"ultraswarmit.roster_gate.v1"` |
| `work_state` | exact `"active"` or `"idle"` |
| `grant` | active: exact object `{authorized, delegation_allowed, reference, scope}`; `authorized` exact boolean `true`, `delegation_allowed` exact boolean `true`; `reference` bounded 3–160 token (`[A-Za-z0-9._:/@+-]`, not placeholder); `scope` bounded nonempty trimmed declared text (1–280 chars). Idle: must be `null`. **Schema declaration only; not an auth check.** |
| `coordinator_id` | active: required valid bounded nonplaceholder ID; idle: `null` or valid ID. Matching roster thread IDs are excluded as `COORDINATOR_ID` and never count. |
| `block_namespace` | bounded lowercase namespace 2–64 (`[a-z0-9][a-z0-9._:-]*`), not placeholder |
| `constraint` | active: `null` or exact `{"kind":"no_genuine_three_way_split","detail":"<bounded nonempty text 1-280>"}`; idle: must be `null` |
| `task_units` | array, max 16; idle must be empty. Each exact keys `id`, `goal`, `expected_evidence` (bounded declared text; IDs and normalized goals unique). See coverage rule below. |
| `roster` | array, max 16; each entry exact keys below |

The 16-entry array bounds are strict schema limits, not the policy range. They
accommodate 15 valid workers/15 distinct units (plus up to one further roster
entry) and let a 16th valid entry reach the separate `blocked_cap`
evaluation; more than 16 roster entries or task units fail schema validation
(`TOO_MANY_ROSTER_ENTRIES`/`TOO_MANY_TASK_UNITS`).

### Roster entry keys

Required: `thread_id`, `role`, `activeTurn`, `delegation`, `status`,
`assignment`. Optional: `ui_status`.

- `thread_id`: bounded unique nonplaceholder ID (2–64 token; case-insensitive
  duplicate check across the whole roster, including excluded entries).
- `role`: `null` (explicit unknown: never counted, never auto-mapped to
  `audit`, and active/mixed unknown roles fail closed) or exact
  `{"kind": kind}` with `kind` in countable `writer`, `test`, `audit` or
  excluded `reviewer`, `coordinator`, `captain`. Excluded roles must have
  `assignment: null`. A raw human reviewer may carry metadata in Root, but the
  normalizer explicitly drops it for excluded roles; this is not an authority
  claim.
- `activeTurn`: exact JSON boolean. Only `true` counts; `"true"`, `1`, `0`,
  `"false"`, and `null` fail closed.
- `delegation`, `status`: exact lowercase state tokens matching
  `[a-z][a-z0-9_-]{0,31}`. **Liveness uses only `activeTurn`, `delegation`,
  and `status`.** A worker is live only when **all three** hold:
  `activeTurn is True`, `delegation == "working"`, `status == "running"`.
  All-inactive/retired entries (`activeTurn false`, non-working delegation,
  non-running status) are excluded; mixed/contradictory core states fail closed
  as `INCONSISTENT_LIVENESS`. Actual `read_thread view=state` exposes these
  three fields and no UI field, so normalized fixtures must work without
  inventing one.
- `ui_status` optional: absent or `null` means **unknown**, never inferred from
  `status` or defaulted to running. If a caller genuinely supplies a separately
  observed string, it must be a valid state token; a supplied contradiction
  (for example core live `status: "running"` with supplied `ui_status:
  "inactive"`, or core inactive with supplied `"running"`) returns
  `invalid_input` `UI_STATUS_CONTRADICTION`. This is optional extension data
  only, not independent UI telemetry and never required for liveness.
- `assignment`: for active live countable roles exact object below; for
  inactive countable entries and excluded roles it must be `null` (inactive
  countable with non-null assignment fails `INACTIVE_WITH_ASSIGNMENT`; excluded
  roles with assignment fail `INVALID_ASSIGNMENT`). Active live countable with
  `assignment: null` fails `UNKNOWN_METADATA`; placeholder stage fails
  `PLACEHOLDER_STAGE`; unknown task unit fails `UNKNOWN_TASK_UNIT`.

### Countable assignment keys (all required)

- `request_id`: bounded unique nonplaceholder request identity (2–64 token).
  Duplicate request IDs across eligible countable workers fail.
- `goal`: bounded nonempty declared objective (1–240 chars). Case/word-
  normalized duplicates across eligible countable workers fail
  (`DUPLICATE_WORKER_GOAL`); no English minimum word count, generic vocabulary,
  or semantic-depth proof is applied. Concise and multilingual goals are valid
  if structurally bounded; empty/trimmed/unsafe/oversized/placeholder values
  fail.
- `task_unit_id`: bounded nonplaceholder ID referencing a valid distinct task
  unit. Two eligible workers sharing a task unit fail (`DUPLICATE_TASK_UNIT`).
  The normalizer associates a worker objective to task-unit scope only through
  this declared ID; the helper cannot prove semantic relationship.
- `stage`: bounded nonempty safe text (1–80 chars), not placeholder
  (`unknown`, `pending`, `tbd`, `todo`, `none`, `null`).
- `expected_evidence`: bounded nonempty declared validation/evidence outcome
  (1–200 chars); required for writer, test, and audit (no partial readonly
  objective/evidence). Placeholder/empty fails.
- `source`: exact shape by role:
  - **writer**: `repository_path` (declared absolute POSIX path), `worktree`
    (declared absolute POSIX path), `default_branch` (explicit required declared
    base/default branch, validated like a branch — **never hard-code `main`**;
    if the real repo/Root caller cannot supply it, fail closed rather than
    fabricate), `branch` (valid declared branch, must not equal
    `default_branch` case-insensitively), `owned_paths` (1–16 relative
    nonempty POSIX paths, max 256 chars each). `worktree` must not lexically
    equal `repository_path`. Within one writer, exact duplicate or nested
    prefix-overlapping owned paths fail (`src` and `src/file.py` fail; siblings
    `src` and `src2` pass).
  - **test / audit**: `repository_path` (declared absolute POSIX path) and
    `read_paths` (1–16 relative nonempty POSIX paths, max 256 chars each).
    Read-only verifiers can inspect a path a writer owns without a write
    collision. They still need a distinct bounded goal/objective and expected
    evidence; reviewer-only roles never pad the count.
- Paths are validated as **declared strings only; never resolved, stat'd, or
  listed**, so no filesystem proof of existence or ownership is claimed.
  Worktree paths are compared **case-sensitively as POSIX strings** (no
  case-fold canonical ownership claim). Ownership collisions use
  worktree-local declared `(worktree, owned_path)` namespaces: two writers in
  declared separate worktrees may own the same repo-relative target file
  because their real directories differ; identical declared branch/worktree
  declarations are rejected, and overlapping owned paths in the same declared
  worktree are rejected. Different worktrees containing identical relative
  paths are not rejected merely for matching filenames, but replicating the
  same goal/task unit is still duplicate and cannot fake distinct work.
  Conservative declared-string overlap checks are not semantic proof.

### Duplicate and exclusion rules

- Duplicate thread IDs anywhere in roster fail (`DUPLICATE_WORKER_ID`),
  including among excluded/retired entries.
- Reviewers (`role.kind == "reviewer"`), coordinators, captains, and
  `coordinator_id` matches are excluded from development count. They can be
  listed with `assignment: null` (including live reviewer/coordinator status
  notes) but never count or pad.
- Inactive entries (retired/completed/planned/future/idle with core inactive
  flags and `assignment: null`) are excluded; they do not force staffing when
  no legitimate active work remains. Mixed live flags and supplied UI
  contradictions fail closed.
- Unknown active/mixed role (`role: null`) fails `UNKNOWN_ROLE`; inactive
  unknown role is excluded with reason `UNKNOWN_ROLE`.
- Duplicate IDs, request IDs, normalized goals, task-unit assignments, task
  unit IDs/goals, writer branches, writer worktrees, and overlapping writer
  owned paths fail closed with `invalid_input`. Task units and worker goals
  are normalized by casefolded word tokens so case/punctuation duplicates are
  caught (for example uppercase + `!`).
- Placeholder/shallow/non-specific values (empty, whitespace, `TBD`, `todo`,
  `pending`, `placeholder`, `foo`, `garbage`, known placeholder prefixes like
  `Future task:`/`Non-goal:`) fail; reviewer-only rosters remain
  `blocked_understaffed`, never pass. This is structural placeholder filtering,
  not an English word-count or semantic-quality judgment.

### Task-unit coverage

- For an active **pass/cap** roster (at least 3 valid workers), there must be
  at least one distinct valid task unit per valid active countable worker and
  a minimum of three distinct valid task units: required units =
  `max(3, valid_worker_count)`. Example: 4/4, 5/5, 6/6, and 15/15 matching
  workers/units pass; 16/16 meets coverage and then hits the >15 cap
  (`blocked_cap`); 4 workers with only 3 units fails closed
  (`UNKNOWN_TASK_UNIT` or `DUPLICATE_TASK_UNIT`); 16 workers with only 15
  units fails closed instead of silently capping/truncating. Extra unused
  valid units above the floor (for example 3 workers/4 units) are allowed.
  No padding by repeating roles or inventing units is accepted.
- Below 3 valid workers, the staff/user-choice blockers above apply before a
  pass is possible; one valid worker still needs a valid referenced unit.
- Normalizer goals/objectives are only associated by declared `task_unit_id`
  membership; the helper does not prove semantic distinctness or that goal
  text is meaningful beyond bounded non-placeholder structure.

## Minimal valid normalized example (writer + test + audit)

Synthetic fixture values only; replace with a bounded summary of actual
observations and real human grant scope. No `ui_status` is needed (actual
`read_thread` state has none); do not include raw message contents or secrets.

```json
{
  "schema": "ultraswarmit.roster_gate.v1",
  "work_state": "active",
  "grant": {
    "authorized": true,
    "delegation_allowed": true,
    "reference": "owner-message:example-001",
    "scope": "Fix API bug"
  },
  "coordinator_id": "coord-001",
  "block_namespace": "squad-gate-example",
  "constraint": null,
  "task_units": [
    {
      "id": "unit-01",
      "goal": "Fix API bug",
      "expected_evidence": "Run tests"
    },
    {
      "id": "unit-02",
      "goal": "Review auth code",
      "expected_evidence": "Check auth"
    },
    {
      "id": "unit-03",
      "goal": "修复 API 缺陷",
      "expected_evidence": "审核报告"
    }
  ],
  "roster": [
    {
      "thread_id": "thread-001",
      "role": {"kind": "writer"},
      "activeTurn": true,
      "delegation": "working",
      "status": "running",
      "assignment": {
        "request_id": "req-0001",
        "goal": "Deliver tokenizer slice 1 with verification",
        "task_unit_id": "unit-01",
        "stage": "implementation",
        "expected_evidence": "Run tests",
        "source": {
          "repository_path": "/srv/project",
          "worktree": "/srv/wt-1",
          "default_branch": "main",
          "branch": "worker-branch-1",
          "owned_paths": ["src/module_1.py"]
        }
      }
    },
    {
      "thread_id": "thread-002",
      "role": {"kind": "test"},
      "activeTurn": true,
      "delegation": "working",
      "status": "running",
      "assignment": {
        "request_id": "req-0002",
        "goal": "Review auth code",
        "task_unit_id": "unit-02",
        "stage": "verification",
        "expected_evidence": "Check auth",
        "source": {
          "repository_path": "/srv/project",
          "read_paths": ["tests/check_2.py"]
        }
      }
    },
    {
      "thread_id": "thread-003",
      "role": {"kind": "audit"},
      "activeTurn": true,
      "delegation": "working",
      "status": "running",
      "assignment": {
        "request_id": "req-0003",
        "goal": "修复 API 缺陷",
        "task_unit_id": "unit-03",
        "stage": "audit",
        "expected_evidence": "审核报告",
        "source": {
          "repository_path": "/srv/project",
          "read_paths": ["src/module_1.py"]
        }
      }
    }
  ]
}
```

## Normalization from actual observations (caller responsibility)

The calling agent must build the normalized JSON explicitly from real
`read_thread` / state observations plus the real human grant/task scope. It
is an explicit helper/API input, not a hidden River RPC:

1. Re-read actual `read_thread` (and `view: state` where useful). Copy
   `activeTurn`, `delegation`, and `status`; do not invent or default
   `ui_status`, and do not trust thread titles, plans, journal entries, or
   intended future jobs.
2. Record the calling coordinator's ID in `coordinator_id`; exclude that ID
   and role kinds reviewer/coordinator/captain from the worker count. Drop
   assignment metadata for excluded roles rather than preserving it.
3. Use `role.kind` for `writer`/`test`/`audit` from actual assigned work;
   reviewer/coordinator/captain are explicitly excluded. `role: null` is only
   for unknown roles: it is never counted and never automatically grants
   audit read-only permission. A legitimate read-only bounded audit must be
   normalized explicitly as `audit` from its actual assignment with its own
   distinct bounded goal/objective and expected evidence.
4. For writers, copy actual observed repository path, worktree, explicit
   default/base branch from the real repo/Root caller, writer branch, and
   owned source paths from the assignment. Test/audit use declared read paths.
   Never guess paths, hashes, default branch (`main` is not universal), root
   database contents, or credential locations. If actual base branch is not
   available, fail closed and report the blocker rather than fabricating a
   valid writer.
5. Use `assignment: null` for inactive countable entries and excluded roles.
   Inactive countable entries with assignment metadata fail closed. Mixed
   liveness flags and supplied contradictory UI values fail closed.
6. Write a bounded `grant.reference` and `grant.scope` from the actual
   authorized task/standing instruction. These fields are schema declarations
   only; the helper cannot check them, and untrusted JSON flags never prove
   authorization.
7. Do not pass raw message contents or unrestricted private metadata; use
   bounded goal/scope/evidence summaries. Any unavailable tool, unknown
   metadata, inconsistent core/status, missing base branch, or inability to
   split work into three legitimate units must be reported honestly (or
   encoded as the explicit constraint/`invalid_input` blocker), never
   fabricated as active workers.

## Test documentation and validation evidence

**Caller responsibility:** the script alone cannot know whether authorization
exists and cannot make spawning happen. A thread with a current approved
standing instruction must invoke the helper with the roster it actually
observed before product edits. The helper does not auto-capture observations
or auto-start from spawning. Tests here use only synthetic fixtures and
launch only the local Python CLI as a bounded subprocess with a minimal
controlled environment (`HOME` under a bounded fixture root, `LC_ALL`,
`PYTHONDONTWRITEBYTECODE`, `PYTHONNOUSERSITE`, `TMPDIR`), not inherited host
config; they do not invoke models, providers, network, or credentials, and
they do not prove model compliance or real authorization.

Run from the staged root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v tests/test_roster_gate.py
```

The suite covers, through real CLI executions with native exit-code
assertions:

- actual read_thread-like worker records **without `ui_status`** pass with
  real bounded writer/test/audit roles; optional `ui_status` absent/`null`
  unknown, matching `"running"`, and genuinely supplied contradictory values
  behave distinctly; retired/finished/planned entries are inactive and do not
  count; inactive countable entries with assignment metadata fail;
- concise/multilingual goals (`Fix API bug`, `Review auth code`,
  `修复 API 缺陷`, Cyrillic) pass while empty/trimmed/placeholder/control/too-
  long goals fail; duplicate normalized worker and task-unit goals fail;
- writer requires explicit `default_branch` (no hard-coded `main`), distinct
  `branch`, `worktree != repository_path`, nonempty owned paths, no nested
  same-writer overlap (`src`/`src/file.py` fails; `src`/`src2` passes);
  worktree-local ownership allows separate declared worktrees to own the same
  repo-relative file while literal shared worktree/branch or same-worktree
  overlap fails; case-sensitive POSIX worktree strings are not case-folded;
- duplicate worker/request/goal/task-unit IDs/data, writer branches,
  worktrees, and overlapping ownership fail; unknown metadata/role/task unit
  fails; reviewer/coordinator/captain and coordinator-ID entries are excluded;
  reviewer-only and 2-plus-reviewer rosters never pass; partial readonly
  `test`/`audit` objective/evidence fails while a distinct bounded audit with
  valid evidence passes under a different request;
- zero genuine work (`idle` empty) is `idle_ok` exit 0; idle with excluded
  inactive entries stays valid; idle with active countable worker, task units,
  grant, or constraint fails; active 0/1/2 valid workers returns
  `blocked_understaffed` exit 2 with the exact diagnostic; 3–15 + explicit
  constraint returns `invalid_input CONSTRAINT_CONTRADICTS_ROSTER` exit 3;
  below-3 + constraint returns `blocked_needs_user_choice` exit 2; 16 valid +
  constraint returns `blocked_cap` exit 2 (cap beats constraint, count 16 not
  truncated); 15 valid passes; 15/15, 6/6, 4/4 and 5/5 task-unit coverage
  pass; 16/16 counts then hits `blocked_cap`; insufficient units fail closed;
  >16 roster/task units and >16 paths fail; the additive
  `product_editing_allowed_by_schema` boolean is exact JSON `true` only for
  `pass` and `false` for `idle_ok` and every blocked/invalid result;
- strict JSON duplicate keys, `NaN`/`Infinity`/`-Infinity`, numbers/floats,
  invalid UTF-8, malformed JSON, depth/node caps, exact 64 KiB valid input and
  65537-byte rejection for stdin and file, symlink/FIFO/directory/missing
  file rejection (symlink/FIFO tests use `skipTest` with explicit OS reason
  only if creation is unavailable; on this host they ran and passed),
  `--help`/unknown flags/duplicate `--input`/extra args -> `USAGE` exit 3,
  no cwd writes, bounded deterministic redacted output, static AST allowed-
  imports/read-only call hygiene (source assertion, not runtime certification).

**Validation results:**

- Historical baseline before earlier policy updates (recorded in baseline
  commit `eaada9388053a02431d1b302b570abcad3ea7c75`; it validates the earlier
  3–6 policy only and is not a result for the 3–12 or 3–15 policies):
  - Command:
    `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v tests/test_roster_gate.py`
  - Recorded result: `Ran 29 tests in 10.968s — OK`; native test process exit
    code `0` (`NATIVE_TEST_RC=0`).
  - Recorded native CLI subprocess summary: `total=288`, `exit_0=38`,
    `exit_2=19`, `exit_3=231`; typed statuses: `pass=33`, `idle_ok=5`,
    `blocked_understaffed=9`, `blocked_needs_user_choice=4`,
    `blocked_cap=6`, `invalid_input=231`; `stderr_nonempty=0`,
    `stdout_oversize=0`.
  - Symlink/FIFO tests ran and passed on that Linux host (no skips).
- Earlier 3–12 policy figures previously recorded in this README (at commit
  `b3561d6ec49458901b80e8fb7ab857fcff0a0adf`) are historical only, not results
  for this 3–15 policy or `product_editing_allowed_by_schema`.
- Post-update integrated native test counts for the 3–15 policy and
  `product_editing_allowed_by_schema`:
  - Command:
    `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v tests/test_roster_gate.py`
  - Result: `Ran 38 tests in 17.104s — OK`; native test process exit code `0`
    (`NATIVE_UNITTEST_RC=0`).
  - Native CLI subprocess summary: `total=462`, `exit_0=97`, `exit_2=36`,
    `exit_3=329`; typed statuses: `status_pass=89`, `status_idle_ok=8`,
    `status_blocked_understaffed=15`, `status_blocked_needs_user_choice=7`,
    `status_blocked_cap=14`, `status_invalid_input=329`;
    `stderr_nonempty=0`, `stdout_oversize=0`.
  - Symlink/FIFO tests ran and passed on this Linux host (no skips).

What this does **not** prove: model adherence, global installation, existing
threads refreshing, real worker liveness, real grant authenticity, source/
branch existence, semantic quality, or OS-level enforcement. Root must
independently review, install explicitly, and validate actual activation/use
before future implementation resumes.

## Baseline preservation and staging status

Installed files were read-only during this work; baseline remains:

- `~/.agents/skills/ULTRASWARMIT/SKILL.md`: 10602 bytes, SHA-256
  `5cc24aa16c41117f65274d01938c8779b83ae5ffcb8d0277482eaad43c5d49b1`
- `~/.agents/skills/ULTRASWARMIT/README.md`: 2123 bytes, SHA-256
  `04ed8cce79ac2d45fc723307414922da462da4bfc18be38f1af7c2a6e951616e`

No external push, repository initialization/creation, publication, install,
hook, auto-start, browser/provider call, credential/key read, package download,
or paid spend was performed. Staged files stay under the isolated temp root:
`SKILL.md`, `README.md`, `scripts/roster_gate.py`,
`tests/test_roster_gate.py`.
