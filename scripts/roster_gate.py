#!/usr/bin/env python3
"""Read-only ULTRASWARMIT normalized roster gate (stdlib only).

This is a bounded input validator, not a River RPC bridge, authorization
checker, scheduler, daemon, auto-hook, or spawner.  The calling agent must
observe actual thread state, normalize it explicitly, and invoke this helper
under the current thread's standing instruction before product edits.

Liveness uses only the actual read_thread/state fields ``activeTurn``,
``delegation``, and ``status``.  No UI status is required or inferred.  An
optional ``ui_status`` field, when present and non-null, is a separately
supplied observation; a supplied contradiction is invalid, absence is unknown.

No file writes, network access, process spawning, credential access,
environment-variable reads, eval/exec, or polling loops.  JSON input is
strict: duplicate keys, NaN/Infinity/-Infinity, floats, and all JSON numbers
are rejected because schema v1 uses only strings, booleans, arrays, objects,
and null.  All iteration is finite and bounded by input size and caps.
"""

import json
import os
import re
import stat
import sys

SCHEMA_ID = "ultraswarmit.roster_gate.v1"
RESULT_SCHEMA = "ultraswarmit.roster_gate.result.v1"
PROOF_SCOPE = "schema_and_consistency_only"

MIN_WORKERS = 3
MAX_WORKERS = 15
MIN_TASK_UNITS = 3
MAX_TASK_UNITS = 16
MAX_ROSTER_ENTRIES = 16
MAX_INPUT_BYTES = 65536
MAX_OUTPUT_BYTES = 32768
MAX_JSON_DEPTH = 8
MAX_JSON_NODES = 4000

MAX_ID_LEN = 64
MAX_AUTH_REF_LEN = 160
MAX_SCOPE_LEN = 280
MAX_GOAL_LEN = 240
MAX_PATH_LEN = 256
MAX_STAGE_LEN = 80
MAX_EVIDENCE_LEN = 200
MAX_PATHS_PER_WORKER = 16
MAX_DIAGNOSTIC_IDS = 8
MAX_ERRORS = 16

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,63}$")
NAMESPACE_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,63}$")
AUTH_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{2,159}$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
STATE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

TOP_KEYS = frozenset(
    {
        "schema",
        "work_state",
        "grant",
        "coordinator_id",
        "block_namespace",
        "constraint",
        "task_units",
        "roster",
    }
)
GRANT_KEYS = frozenset({"authorized", "delegation_allowed", "reference", "scope"})
CONSTRAINT_KEYS = frozenset({"kind", "detail"})
TASK_UNIT_KEYS = frozenset({"id", "goal", "expected_evidence"})
WORKER_REQUIRED_KEYS = frozenset(
    {
        "thread_id",
        "role",
        "activeTurn",
        "delegation",
        "status",
        "assignment",
    }
)
WORKER_OPTIONAL_KEYS = frozenset({"ui_status"})
ROLE_KEYS = frozenset({"kind"})
ASSIGNMENT_KEYS = frozenset(
    {
        "request_id",
        "goal",
        "task_unit_id",
        "stage",
        "expected_evidence",
        "source",
    }
)
WRITER_SOURCE_KEYS = frozenset(
    {
        "repository_path",
        "worktree",
        "default_branch",
        "branch",
        "owned_paths",
    }
)
READONLY_SOURCE_KEYS = frozenset({"repository_path", "read_paths"})

WORK_STATES = frozenset({"active", "idle"})
ROLE_KINDS = frozenset(
    {"writer", "test", "audit", "reviewer", "coordinator", "captain"}
)
COUNTABLE_ROLE_KINDS = frozenset({"writer", "test", "audit"})
EXCLUDED_ROLE_KINDS = frozenset({"reviewer", "coordinator", "captain"})
EXCLUDED_ROLE_REASONS = {
    "reviewer": "EXCLUDED_REVIEWER",
    "coordinator": "EXCLUDED_COORDINATOR",
    "captain": "EXCLUDED_CAPTAIN",
}
CONSTRAINT_KIND = "no_genuine_three_way_split"

PLACEHOLDER_IDS = frozenset(
    {
        "pending",
        "tbd",
        "todo",
        "unknown",
        "none",
        "null",
        "n/a",
        "na",
        "request",
        "req",
        "task",
        "worker",
        "unit",
        "foo",
        "bar",
        "x",
    }
)
PLACEHOLDER_NAMESPACES = frozenset(
    {"pending", "tbd", "todo", "unknown", "none", "null"}
)
PLACEHOLDER_BRANCHES = frozenset(
    {"head", "pending", "tbd", "todo", "unknown", "none", "null"}
)
PLACEHOLDER_STAGES = frozenset(
    {"unknown", "pending", "tbd", "todo", "none", "null"}
)
PLACEHOLDER_TEXT_EXACT = frozenset(
    {
        "tbd",
        "todo",
        "pending",
        "placeholder",
        "none",
        "null",
        "n/a",
        "na",
        "foo",
        "bar",
        "baz",
        "garbage",
        "unknown",
        "x",
    }
)
PLACEHOLDER_TEXT_PREFIXES = (
    "tbd",
    "todo",
    "pending",
    "placeholder",
    "lorem ipsum",
    "non goal",
    "future job",
    "future task",
    "future work",
    "planned job",
    "planned task",
)


class InvalidInput(Exception):
    """Safe, bounded schema/I/O error.  Never carries raw input values."""

    def __init__(self, code, field=None):
        super().__init__(code)
        self.code = code
        self.field = field


def _fail(code, field=None):
    raise InvalidInput(code, field)


def _has_unsafe_text(value):
    for ch in value:
        point = ord(ch)
        if point < 32 or point == 127 or 0xD800 <= point <= 0xDFFF:
            return True
    return False


def _exact_keys(value, required, field):
    if type(value) is not dict:
        _fail("INVALID_TYPE", field)
    if set(value.keys()) != required:
        _fail("SCHEMA_FIELD_MISMATCH", field)


def _exact_keys_with_optional(value, required, optional, field):
    if type(value) is not dict:
        _fail("INVALID_TYPE", field)
    keys = set(value.keys())
    if not required.issubset(keys) or not keys.issubset(required | optional):
        _fail("SCHEMA_FIELD_MISMATCH", field)


def _require_str(value, field):
    if type(value) is not str:
        _fail("INVALID_TYPE", field)
    return value


def _validate_id(value, field):
    _require_str(value, field)
    if not ID_RE.fullmatch(value):
        _fail("INVALID_ID", field)
    if value.casefold() in PLACEHOLDER_IDS:
        _fail("PLACEHOLDER_ID", field)
    return value


def _validate_namespace(value, field):
    _require_str(value, field)
    if not NAMESPACE_RE.fullmatch(value) or value.casefold() in PLACEHOLDER_NAMESPACES:
        _fail("INVALID_BLOCK_NAMESPACE", field)
    return value


def _validate_state(value, field):
    _require_str(value, field)
    if not STATE_RE.fullmatch(value):
        _fail("INVALID_STATE", field)
    return value


def _normalize_text(value):
    return " ".join(WORD_RE.findall(value.casefold()))


def _validate_bounded_text(value, field, max_chars, label):
    """Mechanically bounded declared text; this is not semantic proof.

    No English word-count or vocabulary heuristic is used.  Only structure is
    checked: string type, nonempty trimmed length, maximum length, safe UTF-8
    without control/surrogate points, at least one alphanumeric character, and
    small exact/prefix placeholder rejection.  Semantic specificity and
    authorization remain caller/owner responsibilities.
    """
    _require_str(value, field)
    if len(value) < 1 or len(value) > max_chars:
        _fail("INVALID_" + label, field)
    if value != value.strip():
        _fail("INVALID_" + label, field)
    if _has_unsafe_text(value):
        _fail("INVALID_" + label, field)
    if not any(ch.isalnum() for ch in value):
        _fail("PLACEHOLDER_" + label, field)
    normalized = _normalize_text(value)
    if not normalized:
        _fail("PLACEHOLDER_" + label, field)
    if normalized in PLACEHOLDER_TEXT_EXACT:
        _fail("PLACEHOLDER_" + label, field)
    for prefix in PLACEHOLDER_TEXT_PREFIXES:
        if normalized == prefix or normalized.startswith(prefix + " "):
            _fail("PLACEHOLDER_" + label, field)
    return value


def _validate_grant(value, field):
    _exact_keys(value, GRANT_KEYS, field)
    authorized = value["authorized"]
    delegation_allowed = value["delegation_allowed"]
    if type(authorized) is not bool or authorized is not True:
        _fail("INVALID_GRANT", field + ".authorized")
    if type(delegation_allowed) is not bool or delegation_allowed is not True:
        _fail("INVALID_GRANT", field + ".delegation_allowed")
    reference = _require_str(value["reference"], field + ".reference")
    if (
        not AUTH_REF_RE.fullmatch(reference)
        or reference.casefold() in PLACEHOLDER_IDS
    ):
        _fail("INVALID_AUTHORIZATION_REFERENCE", field + ".reference")
    scope = _validate_bounded_text(
        value["scope"], field + ".scope", MAX_SCOPE_LEN, "SCOPE"
    )
    return {"reference": reference, "scope": scope}


def _validate_constraint(value, field):
    if value is None:
        return None
    _exact_keys(value, CONSTRAINT_KEYS, field)
    kind = _require_str(value["kind"], field + ".kind")
    if kind != CONSTRAINT_KIND:
        _fail("INVALID_CONSTRAINT", field + ".kind")
    detail = _validate_bounded_text(
        value["detail"], field + ".detail", MAX_SCOPE_LEN, "CONSTRAINT"
    )
    return {"kind": kind, "detail": detail}


def _validate_stage(value, field):
    _require_str(value, field)
    if (
        len(value) < 1
        or len(value) > MAX_STAGE_LEN
        or value != value.strip()
        or _has_unsafe_text(value)
    ):
        _fail("INVALID_STAGE", field)
    if not any(ch.isalnum() for ch in value):
        _fail("PLACEHOLDER_STAGE", field)
    if value.casefold() in PLACEHOLDER_STAGES:
        _fail("PLACEHOLDER_STAGE", field)
    return value


def _validate_branch(value, field):
    _require_str(value, field)
    if (
        len(value) < 1
        or len(value) > 128
        or not BRANCH_RE.fullmatch(value)
        or ".." in value
        or "@{" in value
        or "//" in value
        or value.endswith("/")
        or value.endswith(".")
        or value.endswith(".lock")
        or value.casefold() in PLACEHOLDER_BRANCHES
    ):
        _fail("INVALID_BRANCH", field)
    return value


def _validate_path(value, field, relative):
    _require_str(value, field)
    if len(value) < 1 or len(value) > MAX_PATH_LEN:
        _fail("INVALID_PATH", field)
    if value != value.strip() or _has_unsafe_text(value) or "\\" in value:
        _fail("INVALID_PATH", field)
    if relative:
        if value.startswith("/") or value.endswith("/"):
            _fail("INVALID_PATH", field)
        if any(ch in value for ch in "*?[]"):
            _fail("INVALID_PATH", field)
        parts = value.split("/")
    else:
        if (
            value == "/"
            or not value.startswith("/")
            or value.startswith("//")
            or value.endswith("/")
        ):
            _fail("INVALID_PATH", field)
        parts = value.split("/")[1:]
    for part in parts:
        if part in ("", ".", ".."):
            _fail("INVALID_PATH", field)
    return value


def _paths_overlap(path_a, path_b):
    return (
        path_a == path_b
        or path_a.startswith(path_b + "/")
        or path_b.startswith(path_a + "/")
    )


def _validate_path_list(value, field):
    if type(value) is not list:
        _fail("INVALID_TYPE", field)
    if len(value) < 1 or len(value) > MAX_PATHS_PER_WORKER:
        _fail("INVALID_SOURCE", field)
    seen = set()
    paths = []
    for index, item in enumerate(value):
        item_field = field + "[" + str(index) + "]"
        path = _validate_path(item, item_field, relative=True)
        if path in seen:
            _fail("DUPLICATE_PATH_IN_SOURCE", item_field)
        seen.add(path)
        paths.append(path)
    return tuple(paths)


def _validate_writer_paths_not_nested(paths, field):
    for first in range(len(paths)):
        for second in range(first + 1, len(paths)):
            if _paths_overlap(paths[first], paths[second]):
                _fail("OVERLAPPING_OWNED_PATH", field)


def _validate_source(value, role_kind, field):
    if role_kind == "writer":
        _exact_keys(value, WRITER_SOURCE_KEYS, field)
        repository_path = _validate_path(
            value["repository_path"], field + ".repository_path", relative=False
        )
        worktree = _validate_path(
            value["worktree"], field + ".worktree", relative=False
        )
        default_branch = _validate_branch(
            value["default_branch"], field + ".default_branch"
        )
        branch = _validate_branch(value["branch"], field + ".branch")
        if branch.casefold() == default_branch.casefold():
            _fail("BRANCH_IS_DEFAULT_BRANCH", field + ".branch")
        if worktree == repository_path:
            _fail("WORKTREE_IS_REPOSITORY", field + ".worktree")
        owned_paths = _validate_path_list(value["owned_paths"], field + ".owned_paths")
        _validate_writer_paths_not_nested(owned_paths, field + ".owned_paths")
        return {
            "repository_path": repository_path,
            "worktree": worktree,
            "default_branch": default_branch,
            "branch": branch,
            "owned_paths": owned_paths,
        }
    _exact_keys(value, READONLY_SOURCE_KEYS, field)
    repository_path = _validate_path(
        value["repository_path"], field + ".repository_path", relative=False
    )
    read_paths = _validate_path_list(value["read_paths"], field + ".read_paths")
    return {"repository_path": repository_path, "read_paths": read_paths}


def _validate_assignment(value, role_kind, field):
    _exact_keys(value, ASSIGNMENT_KEYS, field)
    request_id = _validate_id(value["request_id"], field + ".request_id")
    goal = _validate_bounded_text(
        value["goal"], field + ".goal", MAX_GOAL_LEN, "GOAL"
    )
    task_unit_id = _validate_id(value["task_unit_id"], field + ".task_unit_id")
    stage = _validate_stage(value["stage"], field + ".stage")
    evidence = _validate_bounded_text(
        value["expected_evidence"],
        field + ".expected_evidence",
        MAX_EVIDENCE_LEN,
        "EVIDENCE",
    )
    source = _validate_source(value["source"], role_kind, field + ".source")
    return {
        "request_id": request_id,
        "goal": goal,
        "task_unit_id": task_unit_id,
        "stage": stage,
        "expected_evidence": evidence,
        "source": source,
    }


def _validate_document(obj):
    _exact_keys(obj, TOP_KEYS, "root")
    if type(obj["schema"]) is not str or obj["schema"] != SCHEMA_ID:
        _fail("INVALID_SCHEMA_ID", "schema")
    work_state = obj["work_state"]
    if type(work_state) is not str or work_state not in WORK_STATES:
        _fail("INVALID_WORK_STATE", "work_state")
    block_namespace = _validate_namespace(
        obj["block_namespace"], "block_namespace"
    )

    coordinator_raw = obj["coordinator_id"]
    if coordinator_raw is None:
        if work_state == "active":
            _fail("INVALID_COORDINATOR_ID", "coordinator_id")
        coordinator_id = None
    else:
        coordinator_id = _validate_id(coordinator_raw, "coordinator_id")

    grant_raw = obj["grant"]
    if work_state == "active":
        grant = _validate_grant(grant_raw, "grant")
    else:
        if grant_raw is not None:
            _fail("INVALID_GRANT", "grant")
        grant = None

    constraint_raw = obj["constraint"]
    if work_state == "active":
        constraint = _validate_constraint(constraint_raw, "constraint")
    else:
        if constraint_raw is not None:
            _fail("INVALID_CONSTRAINT", "constraint")
        constraint = None

    task_units_raw = obj["task_units"]
    if type(task_units_raw) is not list:
        _fail("INVALID_TYPE", "task_units")
    if len(task_units_raw) > MAX_TASK_UNITS:
        _fail("TOO_MANY_TASK_UNITS", "task_units")
    task_units = []
    for index, item in enumerate(task_units_raw):
        field = "task_units[" + str(index) + "]"
        _exact_keys(item, TASK_UNIT_KEYS, field)
        unit_id = _validate_id(item["id"], field + ".id")
        goal = _validate_bounded_text(
            item["goal"], field + ".goal", MAX_GOAL_LEN, "GOAL"
        )
        evidence = _validate_bounded_text(
            item["expected_evidence"],
            field + ".expected_evidence",
            MAX_EVIDENCE_LEN,
            "EVIDENCE",
        )
        task_units.append(
            {"id": unit_id, "goal": goal, "expected_evidence": evidence}
        )

    roster_raw = obj["roster"]
    if type(roster_raw) is not list:
        _fail("INVALID_TYPE", "roster")
    if len(roster_raw) > MAX_ROSTER_ENTRIES:
        _fail("TOO_MANY_ROSTER_ENTRIES", "roster")
    roster = []
    for index, item in enumerate(roster_raw):
        field = "roster[" + str(index) + "]"
        _exact_keys_with_optional(
            item, WORKER_REQUIRED_KEYS, WORKER_OPTIONAL_KEYS, field
        )
        thread_id = _validate_id(item["thread_id"], field + ".thread_id")
        role_raw = item["role"]
        if role_raw is None:
            role_kind = None
        else:
            _exact_keys(role_raw, ROLE_KEYS, field + ".role")
            role_kind = _require_str(role_raw["kind"], field + ".role.kind")
            if role_kind not in ROLE_KINDS:
                _fail("INVALID_ROLE", field + ".role.kind")
        active_turn = item["activeTurn"]
        if type(active_turn) is not bool:
            _fail("INVALID_TYPE", field + ".activeTurn")
        delegation = _validate_state(item["delegation"], field + ".delegation")
        status = _validate_state(item["status"], field + ".status")
        if "ui_status" in item:
            if item["ui_status"] is None:
                ui_status = None
            else:
                ui_status = _validate_state(
                    item["ui_status"], field + ".ui_status"
                )
        else:
            ui_status = None
        assignment_raw = item["assignment"]
        core_live = (
            active_turn is True
            and delegation == "working"
            and status == "running"
        )
        core_inactive = (
            active_turn is False
            and delegation != "working"
            and status != "running"
        )
        if role_kind is None:
            if assignment_raw is not None:
                _fail("UNKNOWN_ROLE", field + ".role")
            assignment = None
        elif role_kind in EXCLUDED_ROLE_KINDS:
            if assignment_raw is not None:
                _fail("INVALID_ASSIGNMENT", field + ".assignment")
            assignment = None
        elif assignment_raw is None:
            assignment = None
        else:
            if core_inactive:
                _fail("INACTIVE_WITH_ASSIGNMENT", field + ".assignment")
            assignment = _validate_assignment(
                assignment_raw, role_kind, field + ".assignment"
            )
        roster.append(
            {
                "thread_id": thread_id,
                "role_kind": role_kind,
                "activeTurn": active_turn,
                "delegation": delegation,
                "status": status,
                "ui_status": ui_status,
                "assignment": assignment,
            }
        )

    return {
        "work_state": work_state,
        "coordinator_id": coordinator_id,
        "grant": grant,
        "block_namespace": block_namespace,
        "constraint": constraint,
        "task_units": task_units,
        "roster": roster,
    }


def _owned_paths_overlap(paths_a, paths_b):
    for path_a in paths_a:
        for path_b in paths_b:
            if _paths_overlap(path_a, path_b):
                return True
    return False


def _base_result(status, exit_code, work_state, next_action, diagnostic):
    return {
        "schema": RESULT_SCHEMA,
        "status": status,
        "exit_code": exit_code,
        "work_state": work_state,
        "min_workers": MIN_WORKERS,
        "max_workers": MAX_WORKERS,
        "min_task_units": MIN_TASK_UNITS,
        "policy": {
            "min_workers": MIN_WORKERS,
            "max_workers": MAX_WORKERS,
            "min_task_units": MIN_TASK_UNITS,
        },
        "proof_scope": PROOF_SCOPE,
        "product_editing_allowed_by_schema": False,
        "valid_worker_count": 0,
        "valid_workers": [],
        "task_unit_count": 0,
        "excluded_count": 0,
        "excluded": [],
        "errors": [],
        "next_action": next_action,
        "diagnostic": diagnostic,
    }


def _error_entry(code, field=None, thread_ids=None):
    entry = {"code": code}
    if field is not None:
        entry["field"] = field
    if thread_ids:
        ids = sorted(set(thread_ids), key=str.casefold)
        entry["thread_ids"] = ids[:MAX_DIAGNOSTIC_IDS]
        if len(ids) > MAX_DIAGNOSTIC_IDS:
            entry["additional_thread_ids"] = len(ids) - MAX_DIAGNOSTIC_IDS
    return entry


def _invalid_result(code, field=None, work_state=None):
    result = _base_result(
        "invalid_input",
        3,
        work_state,
        "fix_input",
        (
            "SQUAD GATE INVALID INPUT: payload failed schema or consistency "
            "validation; 0 workers counted. Fix input and rerun before product edits."
        ),
    )
    result["errors"] = [_error_entry(code, field)]
    return result, 3


def _invalid_document_result(errors, excluded, work_state):
    result = _base_result(
        "invalid_input",
        3,
        work_state,
        "fix_input",
        (
            "SQUAD GATE INVALID INPUT: payload failed schema or consistency "
            "validation; 0 workers counted. Fix input and rerun before product edits."
        ),
    )
    result["errors"] = errors
    result["excluded"] = excluded
    result["excluded_count"] = len(excluded)
    return result, 3


def _evaluate_document(doc):
    work_state = doc["work_state"]
    coordinator_id = doc["coordinator_id"]
    constraint = doc["constraint"]
    task_units = doc["task_units"]
    roster = doc["roster"]

    errors = []
    error_keys = set()

    def add_error(code, field=None, thread_ids=None):
        ids = tuple(sorted(set(thread_ids), key=str.casefold)) if thread_ids else ()
        key = (code, field, ids)
        if key in error_keys:
            return
        error_keys.add(key)
        if len(errors) < MAX_ERRORS:
            errors.append(_error_entry(code, field, list(ids) if ids else None))

    excluded = []

    task_id_counts = {}
    task_goal_counts = {}
    for unit in task_units:
        id_key = unit["id"].casefold()
        goal_key = _normalize_text(unit["goal"])
        task_id_counts[id_key] = task_id_counts.get(id_key, 0) + 1
        task_goal_counts[goal_key] = task_goal_counts.get(goal_key, 0) + 1
    for count in task_id_counts.values():
        if count > 1:
            add_error("DUPLICATE_TASK_UNIT_ID", "task_units")
    for count in task_goal_counts.values():
        if count > 1:
            add_error("DUPLICATE_TASK_GOAL", "task_units")
    valid_task_units = {}
    for unit in task_units:
        id_key = unit["id"].casefold()
        goal_key = _normalize_text(unit["goal"])
        if task_id_counts[id_key] > 1 or task_goal_counts[goal_key] > 1:
            continue
        valid_task_units[id_key] = unit

    if work_state == "idle" and task_units:
        add_error("IDLE_TASK_UNITS_PRESENT", "task_units")

    thread_counts = {}
    for worker in roster:
        key = worker["thread_id"].casefold()
        thread_counts[key] = thread_counts.get(key, 0) + 1
    for count in thread_counts.values():
        if count > 1:
            duplicate_ids = [
                worker["thread_id"]
                for worker in roster
                if thread_counts[worker["thread_id"].casefold()] > 1
            ]
            add_error("DUPLICATE_WORKER_ID", "roster", duplicate_ids)
            break

    eligible = []
    for worker in roster:
        thread_id = worker["thread_id"]
        if thread_counts[thread_id.casefold()] > 1:
            excluded.append({"thread_id": thread_id, "reason": "DUPLICATE_WORKER_ID"})
            continue

        role_kind = worker["role_kind"]
        core_live = (
            worker["activeTurn"] is True
            and worker["delegation"] == "working"
            and worker["status"] == "running"
        )
        core_inactive = (
            worker["activeTurn"] is False
            and worker["delegation"] != "working"
            and worker["status"] != "running"
        )
        ui_status = worker["ui_status"]
        ui_contradiction = False
        if ui_status is not None:
            if core_live and ui_status != "running":
                ui_contradiction = True
            elif core_inactive and ui_status == "running":
                ui_contradiction = True

        if role_kind in EXCLUDED_ROLE_KINDS:
            excluded.append(
                {"thread_id": thread_id, "reason": EXCLUDED_ROLE_REASONS[role_kind]}
            )
            continue

        if coordinator_id is not None and thread_id.casefold() == coordinator_id.casefold():
            excluded.append({"thread_id": thread_id, "reason": "COORDINATOR_ID"})
            continue

        if role_kind is None:
            excluded.append({"thread_id": thread_id, "reason": "UNKNOWN_ROLE"})
            if core_live or not core_inactive:
                add_error("UNKNOWN_ROLE", "roster", [thread_id])
            continue

        if ui_contradiction:
            add_error("UI_STATUS_CONTRADICTION", "roster", [thread_id])
            excluded.append(
                {"thread_id": thread_id, "reason": "UI_STATUS_CONTRADICTION"}
            )
            continue
        if core_inactive:
            excluded.append({"thread_id": thread_id, "reason": "INACTIVE"})
            continue
        if not core_live:
            add_error("INCONSISTENT_LIVENESS", "roster", [thread_id])
            excluded.append(
                {"thread_id": thread_id, "reason": "INCONSISTENT_LIVENESS"}
            )
            continue

        if work_state == "idle":
            add_error("IDLE_WITH_ACTIVE_WORKERS", "roster", [thread_id])
            excluded.append(
                {"thread_id": thread_id, "reason": "IDLE_WITH_ACTIVE_WORKERS"}
            )
            continue

        assignment = worker["assignment"]
        if assignment is None:
            add_error("UNKNOWN_METADATA", "roster", [thread_id])
            excluded.append({"thread_id": thread_id, "reason": "UNKNOWN_METADATA"})
            continue
        if assignment["task_unit_id"].casefold() not in valid_task_units:
            add_error("UNKNOWN_TASK_UNIT", "roster", [thread_id])
            excluded.append({"thread_id": thread_id, "reason": "UNKNOWN_TASK_UNIT"})
            continue
        eligible.append(worker)

    groups = {}
    for position, worker in enumerate(eligible):
        assignment = worker["assignment"]
        groups.setdefault(
            ("DUPLICATE_REQUEST_ID", assignment["request_id"].casefold()), []
        ).append(position)
        groups.setdefault(
            ("DUPLICATE_WORKER_GOAL", _normalize_text(assignment["goal"])), []
        ).append(position)
        groups.setdefault(
            ("DUPLICATE_TASK_UNIT", assignment["task_unit_id"].casefold()), []
        ).append(position)
        if worker["role_kind"] == "writer":
            source = assignment["source"]
            groups.setdefault(
                ("DUPLICATE_BRANCH", source["branch"].casefold()), []
            ).append(position)
            groups.setdefault(
                ("DUPLICATE_WORKTREE", source["worktree"]), []
            ).append(position)

    invalid_positions = set()
    for (code, _key), positions in groups.items():
        if len(positions) > 1:
            ids = [eligible[position]["thread_id"] for position in positions]
            add_error(code, "roster", ids)
            for position in positions:
                invalid_positions.add(position)

    writer_positions = [
        position
        for position, worker in enumerate(eligible)
        if worker["role_kind"] == "writer"
    ]
    overlap_ids = set()
    for offset, position_a in enumerate(writer_positions):
        for position_b in writer_positions[offset + 1 :]:
            source_a = eligible[position_a]["assignment"]["source"]
            source_b = eligible[position_b]["assignment"]["source"]
            if source_a["worktree"] != source_b["worktree"]:
                continue
            if _owned_paths_overlap(source_a["owned_paths"], source_b["owned_paths"]):
                invalid_positions.add(position_a)
                invalid_positions.add(position_b)
                overlap_ids.add(eligible[position_a]["thread_id"])
                overlap_ids.add(eligible[position_b]["thread_id"])
    if overlap_ids:
        add_error("OVERLAPPING_OWNED_PATH", "roster", sorted(overlap_ids))

    valid_workers = []
    for position, worker in enumerate(eligible):
        if position in invalid_positions:
            excluded.append(
                {"thread_id": worker["thread_id"], "reason": "DUPLICATE_OR_COLLISION"}
            )
            continue
        assignment = worker["assignment"]
        valid_workers.append(
            {
                "thread_id": worker["thread_id"],
                "role_kind": worker["role_kind"],
                "task_unit_id": assignment["task_unit_id"],
                "request_id": assignment["request_id"],
            }
        )

    valid_workers.sort(key=lambda item: item["thread_id"].casefold())
    excluded.sort(key=lambda item: (item["thread_id"].casefold(), item["reason"]))
    valid_count = len(valid_workers)

    if work_state == "active" and valid_count >= MIN_WORKERS:
        required_units = max(MIN_TASK_UNITS, valid_count)
        if len(valid_task_units) < required_units:
            add_error("INSUFFICIENT_TASK_UNITS", "task_units")

    if errors:
        return _invalid_document_result(errors, excluded, work_state)

    result = _base_result("idle_ok", 0, work_state, "idle", "")
    result["valid_worker_count"] = valid_count
    result["valid_workers"] = valid_workers
    result["task_unit_count"] = len(valid_task_units)
    result["excluded"] = excluded
    result["excluded_count"] = len(excluded)

    if work_state == "idle":
        result["diagnostic"] = (
            "SQUAD GATE IDLE: no authorized meaningful work; "
            "idle with 0 active workers is allowed."
        )
        return result, 0

    if valid_count > MAX_WORKERS:
        result["status"] = "blocked_cap"
        result["exit_code"] = 2
        result["next_action"] = "reduce_to_at_most_15"
        result["diagnostic"] = (
            "SQUAD CAP VIOLATION: "
            + str(valid_count)
            + " real workers > 15. Next: reduce to at most 15 distinct meaningful workers; no product edits."
        )
        return result, 2

    if constraint is not None and valid_count >= MIN_WORKERS:
        add_error("CONSTRAINT_CONTRADICTS_ROSTER", "constraint")
        return _invalid_document_result(errors, excluded, work_state)

    if constraint is not None:
        result["status"] = "blocked_needs_user_choice"
        result["exit_code"] = 2
        result["next_action"] = "ask_human_clarification"
        result["diagnostic"] = (
            "SQUAD GATE NEEDS USER CHOICE: explicit no_genuine_three_way_split "
            "constraint; ask the human to clarify scope or split before code; "
            "do not invent workers or fake units."
        )
        return result, 2

    if valid_count < MIN_WORKERS:
        result["status"] = "blocked_understaffed"
        result["exit_code"] = 2
        result["next_action"] = "delegate_distinct_tasks_or_ask_human"
        result["diagnostic"] = (
            "SQUAD VIOLATION: "
            + str(valid_count)
            + " real workers < 3. Next: delegate distinct bounded tasks or ask the human; no product edits."
        )
        return result, 2

    result["status"] = "pass"
    result["exit_code"] = 0
    result["next_action"] = "proceed"
    result["product_editing_allowed_by_schema"] = True
    result["diagnostic"] = (
        "SQUAD GATE PASS: "
        + str(valid_count)
        + " valid active workers; 3-15 cap and task-unit coverage respected."
    )
    return result, 0


def _strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            _fail("DUPLICATE_JSON_KEY")
        obj[key] = value
    return obj


def _reject_constant(_value):
    _fail("JSON_CONSTANT_NOT_ALLOWED")


def _reject_number(_value):
    _fail("JSON_NUMBER_NOT_ALLOWED")


def _check_json_shape(value):
    stack = [(value, 1)]
    visited = 0
    for _step in range(MAX_JSON_NODES + 1):
        if not stack:
            return
        item, depth = stack.pop()
        visited += 1
        if visited > MAX_JSON_NODES:
            _fail("INPUT_TOO_COMPLEX")
        if depth > MAX_JSON_DEPTH:
            _fail("INPUT_TOO_COMPLEX")
        if type(item) is dict:
            for child in item.values():
                stack.append((child, depth + 1))
        elif type(item) is list:
            for child in item:
                stack.append((child, depth + 1))
    _fail("INPUT_TOO_COMPLEX")


def _parse_json(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("INVALID_UTF8")
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_strict_object,
            parse_constant=_reject_constant,
            parse_int=_reject_number,
            parse_float=_reject_number,
        )
    except InvalidInput:
        raise
    except (ValueError, RecursionError):
        _fail("MALFORMED_JSON")
    _check_json_shape(parsed)
    return parsed


def _read_input(argv):
    if type(argv) is not list:
        _fail("USAGE")
    if len(argv) == 0:
        target = "-"
    elif len(argv) == 1 and argv[0] == "-":
        target = "-"
    elif (
        len(argv) == 1
        and isinstance(argv[0], str)
        and argv[0] != ""
        and not argv[0].startswith("-")
    ):
        target = argv[0]
    elif len(argv) == 2 and argv[0] == "--input" and isinstance(argv[1], str):
        if argv[1] == "":
            _fail("USAGE")
        target = argv[1]
    else:
        _fail("USAGE")
    if target == "-":
        try:
            stream = sys.stdin.buffer
            raw = stream.read(MAX_INPUT_BYTES + 1)
        except (AttributeError, OSError, ValueError):
            _fail("INPUT_READ_FAILED")
        if len(raw) > MAX_INPUT_BYTES:
            _fail("INPUT_TOO_LARGE")
        return raw

    try:
        link_stat = os.lstat(target)
    except OSError:
        _fail("FILE_OPEN_REJECTED")
    if stat.S_ISLNK(link_stat.st_mode):
        _fail("SYMLINK_REJECTED")
    if not stat.S_ISREG(link_stat.st_mode):
        _fail("UNSUPPORTED_FILE_TYPE")

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC

    fd = None
    try:
        try:
            fd = os.open(target, flags)
        except OSError:
            _fail("FILE_OPEN_REJECTED")
        try:
            file_stat = os.fstat(fd)
        except OSError:
            _fail("INPUT_READ_FAILED")
        if not stat.S_ISREG(file_stat.st_mode):
            _fail("UNSUPPORTED_FILE_TYPE")
        if file_stat.st_size > MAX_INPUT_BYTES:
            _fail("INPUT_TOO_LARGE")
        try:
            with os.fdopen(fd, "rb", closefd=True) as handle:
                fd = None
                raw = handle.read(MAX_INPUT_BYTES + 1)
        except OSError:
            _fail("INPUT_READ_FAILED")
        if len(raw) > MAX_INPUT_BYTES:
            _fail("INPUT_TOO_LARGE")
        return raw
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def _emit(result, exit_code):
    text = json.dumps(
        result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    payload = (text + "\n").encode("utf-8")
    if len(payload) > MAX_OUTPUT_BYTES:
        fallback, fallback_code = _invalid_result("OUTPUT_LIMIT_EXCEEDED")
        payload = (
            json.dumps(
                fallback,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
        exit_code = fallback_code
    sys.stdout.buffer.write(payload)
    return exit_code


def main(argv):
    try:
        raw = _read_input(argv)
        parsed = _parse_json(raw)
        document = _validate_document(parsed)
        result, exit_code = _evaluate_document(document)
    except InvalidInput as exc:
        result, exit_code = _invalid_result(exc.code, exc.field)
    except RecursionError:
        result, exit_code = _invalid_result("MALFORMED_JSON")
    except Exception:
        result, exit_code = _invalid_result("INTERNAL_ERROR")
    return _emit(result, exit_code)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
