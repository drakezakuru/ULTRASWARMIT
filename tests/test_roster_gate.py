#!/usr/bin/env python3
"""CLI tests for the staged ULTRASWARMIT read-only roster gate.

IMPORTANT HONESTY LIMITS
The helper is a pure stdlib JSON schema/consistency validator.  It does not
know whether a human authorized a task, cannot observe River thread state,
cannot prove a declaration is true, and cannot spawn workers.  The calling
agent must explicitly normalize actual read_thread/state observations into
this schema and invoke the helper under the current thread's approved standing
instruction before product edits.  These stdlib unittest CLI tests run only
local synthetic fixtures and launch only the local Python CLI (no model or
provider calls); passing tests prove CLI behavior and native exit codes, not
model compliance, authorization, or worker liveness.

Liveness tests use the actual read_thread/state shape (activeTurn, delegation,
status) without ui_status.  Optional ui_status is only an explicit separately
supplied observation; its absence is unknown and never inferred.

All CLI executions use PYTHONDONTWRITEBYTECODE=1, -B, and a minimal controlled
environment (fixture HOME, LC_ALL, PYTHONDONTWRITEBYTECODE, PYTHONNOUSERSITE,
TMPDIR).  Tests create temporary fixture files only in bounded temp directories;
no repository file, installed skill, credential, network, provider, or package
is touched.  The static AST check is only a source hygiene assertion, not a
runtime permission certification.

Policy coverage under test is strict min 3 / max 15 valid active countable
workers: 3-15 pass, 16 valid workers reach blocked_cap without truncation,
and MAX_ROSTER_ENTRIES/MAX_TASK_UNITS remain 16.  Results carry the additive
boolean product_editing_allowed_by_schema, true only for status pass.
"""

import ast
import atexit
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "roster_gate.py"
SCHEMA = "ultraswarmit.roster_gate.v1"
RESULT_SCHEMA = "ultraswarmit.roster_gate.result.v1"
PROOF_SCOPE = "schema_and_consistency_only"
MAX_INPUT_BYTES = 65536
MAX_OUTPUT_BYTES = 32768
MIN_WORKERS = 3
MAX_WORKERS = 15
MIN_TASK_UNITS = 3
MAX_ROSTER_ENTRIES = 16
MAX_TASK_UNITS = 16
MAX_PATHS_PER_WORKER = 16
MIXED_ROLES = ("writer", "writer", "test", "audit")
UNDERSTAFFED_TEMPLATE = (
    "SQUAD VIOLATION: <N> real workers < 3. Next: delegate distinct bounded "
    "tasks or ask the human; no product edits."
)

CLI_COUNTS = Counter()
ALLOWED_STATUSES = {
    "pass",
    "idle_ok",
    "blocked_understaffed",
    "blocked_needs_user_choice",
    "blocked_cap",
    "invalid_input",
}
EXIT_FOR_STATUS = {
    "pass": 0,
    "idle_ok": 0,
    "blocked_understaffed": 2,
    "blocked_needs_user_choice": 2,
    "blocked_cap": 2,
    "invalid_input": 3,
}
NEXT_FOR_STATUS = {
    "pass": "proceed",
    "idle_ok": "idle",
    "blocked_understaffed": "delegate_distinct_tasks_or_ask_human",
    "blocked_needs_user_choice": "ask_human_clarification",
    "blocked_cap": "reduce_to_at_most_15",
    "invalid_input": "fix_input",
}
RESULT_KEYS = frozenset(
    {
        "schema",
        "status",
        "exit_code",
        "work_state",
        "min_workers",
        "max_workers",
        "min_task_units",
        "policy",
        "proof_scope",
        "product_editing_allowed_by_schema",
        "valid_worker_count",
        "valid_workers",
        "task_unit_count",
        "excluded_count",
        "excluded",
        "errors",
        "next_action",
        "diagnostic",
    }
)
NAMES = (
    "tokenizer",
    "grammar",
    "boundary",
    "layout",
    "storage",
    "serializer",
    "validator",
    "migration",
    "telemetry",
    "search",
    "cache",
    "routing",
    "queue",
    "render",
    "indexer",
    "cleanup",
)

_UNSET = object()
_FIXTURE_ENV_ROOT = Path(tempfile.mkdtemp(prefix="ultraswarmit-gate-test-env-"))
_FIXTURE_HOME = _FIXTURE_ENV_ROOT / "home"
_FIXTURE_TMP = _FIXTURE_ENV_ROOT / "tmp"
_FIXTURE_CWD = _FIXTURE_ENV_ROOT / "cwd"
_FIXTURE_HOME.mkdir(parents=True, exist_ok=True)
_FIXTURE_TMP.mkdir(parents=True, exist_ok=True)
_FIXTURE_CWD.mkdir(parents=True, exist_ok=True)
atexit.register(
    lambda: shutil.rmtree(str(_FIXTURE_ENV_ROOT), ignore_errors=True)
)


def minimal_env():
    """Minimal controlled environment; never inherit arbitrary host config."""
    return {
        "HOME": str(_FIXTURE_HOME),
        "LC_ALL": "C",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "TMPDIR": str(_FIXTURE_TMP),
    }


def make_grant():
    return {
        "authorized": True,
        "delegation_allowed": True,
        "reference": "owner-message:fixture-001",
        "scope": "Implement parser module under bounded human grant",
    }


def make_constraint():
    return {
        "kind": "no_genuine_three_way_split",
        "detail": "Parser behavior cannot be safely split into three bounded tasks",
    }


def make_task_units(count):
    units = []
    for index in range(1, count + 1):
        name = NAMES[(index - 1) % len(NAMES)]
        units.append(
            {
                "id": "unit-" + str(index).zfill(2),
                "goal": "Implement parser " + name + " task " + str(index),
                "expected_evidence": "Dedicated unittest validation outcomes",
            }
        )
    return units


def make_source(
    role,
    index,
    *,
    worktree=None,
    branch=None,
    default_branch="main",
    owned_paths=None,
    repository_path="/srv/project",
):
    if role == "writer":
        return {
            "repository_path": repository_path,
            "worktree": worktree if worktree is not None else "/srv/wt-" + str(index),
            "default_branch": default_branch,
            "branch": branch if branch is not None else "worker-branch-" + str(index),
            "owned_paths": (
                list(owned_paths)
                if owned_paths is not None
                else ["src/module_" + str(index) + ".py"]
            ),
        }
    if role == "test":
        return {
            "repository_path": repository_path,
            "read_paths": ["tests/check_" + str(index) + ".py"],
        }
    return {
        "repository_path": repository_path,
        "read_paths": ["audit/check_" + str(index) + ".py"],
    }


def make_worker(index, role="writer", unit_index=None, ui_status=_UNSET):
    unit_number = unit_index if unit_index is not None else index
    name = NAMES[(index - 1) % len(NAMES)]
    stage = {
        "writer": "implementation",
        "test": "verification",
        "audit": "audit",
    }[role]
    worker = {
        "thread_id": "thread-" + str(index).zfill(3),
        "role": {"kind": role},
        "activeTurn": True,
        "delegation": "working",
        "status": "running",
        "assignment": {
            "request_id": "req-" + str(index).zfill(4),
            "goal": "Deliver " + name + " slice " + str(index) + " with verification",
            "task_unit_id": "unit-" + str(unit_number).zfill(2),
            "stage": stage,
            "expected_evidence": "Unittest evidence for slice " + str(index),
            "source": make_source(role, index),
        },
    }
    if ui_status is not _UNSET:
        worker["ui_status"] = ui_status
    return worker


def make_excluded(
    role,
    index,
    *,
    thread_id=None,
    active_turn=False,
    delegation="none",
    status="retired",
    assignment=None,
    ui_status=_UNSET,
):
    entry = {
        "thread_id": thread_id if thread_id is not None else ("aux-" + str(index).zfill(3)),
        "role": None if role is None else {"kind": role},
        "activeTurn": active_turn,
        "delegation": delegation,
        "status": status,
        "assignment": assignment,
    }
    if ui_status is not _UNSET:
        entry["ui_status"] = ui_status
    return entry


def make_workers(count, roles=None):
    if roles is None:
        roles = ("writer", "test", "audit")
    return [
        make_worker(index, roles[(index - 1) % len(roles)])
        for index in range(1, count + 1)
    ]


def make_payload(
    work_state="active",
    unit_count=3,
    roster=None,
    constraint=None,
    grant=None,
    coordinator_id="coord-001",
    task_units=None,
    block_namespace="squad-gate-fixture",
):
    if task_units is None:
        task_units = make_task_units(unit_count) if work_state == "active" else []
    if roster is None:
        if work_state == "active":
            roster = [
                make_worker(1, "writer"),
                make_worker(2, "test"),
                make_worker(3, "audit"),
            ]
        else:
            roster = []
    if work_state == "active" and grant is None:
        grant = make_grant()
    if work_state == "idle" and grant is None:
        grant = None
    if work_state == "idle" and constraint is None:
        constraint = None
    return {
        "schema": SCHEMA,
        "work_state": work_state,
        "grant": grant,
        "coordinator_id": coordinator_id,
        "block_namespace": block_namespace,
        "constraint": constraint,
        "task_units": task_units,
        "roster": roster,
    }


def _record(rc, obj, stdout_bytes, stderr_bytes):
    CLI_COUNTS["total"] += 1
    CLI_COUNTS["exit_" + str(rc)] += 1
    status = obj.get("status", "<none>")
    CLI_COUNTS["status_" + str(status)] += 1
    if stderr_bytes:
        CLI_COUNTS["stderr_nonempty"] += 1
    if len(stdout_bytes) > MAX_OUTPUT_BYTES:
        CLI_COUNTS["stdout_oversize"] += 1


def run_gate_bytes(raw, cli_args=None, cwd=None):
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    args = [] if cli_args is None else list(cli_args)
    completed = subprocess.run(
        [sys.executable, "-B", str(SCRIPT)] + args,
        input=raw,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(cwd) if cwd is not None else str(_FIXTURE_CWD),
        env=minimal_env(),
        timeout=5,
        check=False,
    )
    stdout = completed.stdout
    stderr = completed.stderr
    if stderr:
        raise AssertionError("helper wrote unexpected stderr: " + repr(stderr[:200]))
    if not stdout.endswith(b"\n"):
        raise AssertionError("stdout must be one newline-terminated JSON document")
    lines = stdout.splitlines()
    if len(lines) != 1:
        raise AssertionError("stdout must contain exactly one JSON line")
    try:
        obj = json.loads(stdout.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - test helper diagnostic
        raise AssertionError("stdout was not valid UTF-8 JSON: " + repr(exc))
    if len(stdout) > MAX_OUTPUT_BYTES:
        raise AssertionError("helper stdout exceeded output bound")
    if obj.get("schema") != RESULT_SCHEMA:
        raise AssertionError("result schema mismatch")
    if obj.get("proof_scope") != PROOF_SCOPE:
        raise AssertionError("result proof_scope mismatch")
    if obj.get("status") not in ALLOWED_STATUSES:
        raise AssertionError("unexpected result status")
    if set(obj.keys()) != RESULT_KEYS:
        raise AssertionError("result field set mismatch")
    if "product_editing_allowed_by_schema" not in obj:
        raise AssertionError("result missing product_editing_allowed_by_schema")
    if type(obj["product_editing_allowed_by_schema"]) is not bool:
        raise AssertionError(
            "product_editing_allowed_by_schema must be boolean"
        )
    if obj["product_editing_allowed_by_schema"] != (obj["status"] == "pass"):
        raise AssertionError(
            "product_editing_allowed_by_schema must be true only for pass"
        )
    if completed.returncode != EXIT_FOR_STATUS[obj["status"]]:
        raise AssertionError("native exit code does not match typed status")
    if obj.get("exit_code") != completed.returncode:
        raise AssertionError("result exit_code does not match native exit")
    if obj.get("next_action") != NEXT_FOR_STATUS[obj["status"]]:
        raise AssertionError("result next_action mismatch")
    _record(completed.returncode, obj, stdout, stderr)
    return completed.returncode, obj, stdout, stderr


def run_gate(payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return run_gate_bytes(raw)


def tearDownModule():
    keys = [
        "total",
        "exit_0",
        "exit_2",
        "exit_3",
        "status_pass",
        "status_idle_ok",
        "status_blocked_understaffed",
        "status_blocked_needs_user_choice",
        "status_blocked_cap",
        "status_invalid_input",
        "stderr_nonempty",
        "stdout_oversize",
    ]
    summary = " ".join(key + "=" + str(CLI_COUNTS[key]) for key in keys)
    print("\nROSTER_GATE_CLI_SUMMARY " + summary)


class RosterGateTests(unittest.TestCase):
    def assertResult(self, result, rc, status):
        actual_rc, obj, stdout, stderr = result
        self.assertEqual(actual_rc, rc)
        self.assertEqual(obj["status"], status)
        self.assertEqual(obj["exit_code"], rc)
        self.assertEqual(obj["schema"], RESULT_SCHEMA)
        self.assertEqual(obj["proof_scope"], PROOF_SCOPE)
        self.assertEqual(obj["min_workers"], MIN_WORKERS)
        self.assertEqual(obj["max_workers"], MAX_WORKERS)
        self.assertEqual(obj["min_task_units"], MIN_TASK_UNITS)
        self.assertEqual(
            obj["policy"],
            {
                "min_workers": MIN_WORKERS,
                "max_workers": MAX_WORKERS,
                "min_task_units": MIN_TASK_UNITS,
            },
        )
        self.assertEqual(obj["next_action"], NEXT_FOR_STATUS[status])
        self.assertEqual(set(obj.keys()), set(RESULT_KEYS))
        self.assertIn("work_state", obj)
        self.assertIsInstance(obj["errors"], list)
        self.assertIsInstance(obj["excluded"], list)
        self.assertIsInstance(obj["valid_workers"], list)
        self.assertIsInstance(obj["diagnostic"], str)
        self.assertIn("product_editing_allowed_by_schema", obj)
        self.assertIs(type(obj["product_editing_allowed_by_schema"]), bool)
        self.assertIs(
            obj["product_editing_allowed_by_schema"], status == "pass"
        )
        self.assertEqual(stderr, b"")
        self.assertLessEqual(len(stdout), MAX_OUTPUT_BYTES)
        self.assertTrue(stdout.endswith(b"\n"))
        self.assertNotIn(b"Traceback", stdout)
        return obj

    def assertInvalid(self, result, code=None):
        obj = self.assertResult(result, 3, "invalid_input")
        self.assertEqual(obj["valid_worker_count"], 0)
        self.assertEqual(obj["valid_workers"], [])
        if code is not None:
            codes = [entry["code"] for entry in obj["errors"]]
            self.assertIn(code, codes, msg="errors=" + repr(codes))
        return obj

    def assertUnderstaffed(self, result, count):
        obj = self.assertResult(result, 2, "blocked_understaffed")
        self.assertEqual(obj["valid_worker_count"], count)
        expected = (
            "SQUAD VIOLATION: "
            + str(count)
            + " real workers < 3. Next: delegate distinct bounded tasks or ask the human; no product edits."
        )
        self.assertEqual(obj["diagnostic"], expected)
        self.assertEqual(obj["diagnostic"].count("SQUAD VIOLATION:"), 1)
        self.assertNotIn("again", obj["diagnostic"].lower())
        return obj

    def assertBlockedCap(self, result, count):
        self.assertGreater(count, MAX_WORKERS)
        obj = self.assertResult(result, 2, "blocked_cap")
        self.assertEqual(obj["valid_worker_count"], count)
        self.assertEqual(len(obj["valid_workers"]), count)
        self.assertEqual(obj["next_action"], "reduce_to_at_most_15")
        self.assertIn(str(count), obj["diagnostic"])
        self.assertIn("> 15", obj["diagnostic"])
        self.assertIn("at most 15", obj["diagnostic"])
        self.assertNotIn("> 6", obj["diagnostic"])
        self.assertNotIn("at most 6", obj["diagnostic"])
        self.assertNotIn("> 12", obj["diagnostic"])
        self.assertNotIn("at most 12", obj["diagnostic"])
        self.assertNotIn("SQUAD VIOLATION", obj["diagnostic"])
        self.assertNotIn("NEEDS USER CHOICE", obj["diagnostic"])
        return obj

    # ------------------------------------------------------------------
    # Actual read_thread-like shape, CLI forms, optional UI extension
    # ------------------------------------------------------------------
    def test_01_read_thread_like_payload_without_ui_status_passes(self):
        payload = make_payload()
        self.assertNotIn("ui_status", payload["roster"][0])
        self.assertNotIn("ui_status", payload["roster"][1])
        self.assertNotIn("ui_status", payload["roster"][2])
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 3)
        self.assertEqual(obj["task_unit_count"], 3)
        self.assertEqual(
            [item["role_kind"] for item in obj["valid_workers"]],
            ["writer", "test", "audit"],
        )
        self.assertEqual(
            [item["thread_id"] for item in obj["valid_workers"]],
            ["thread-001", "thread-002", "thread-003"],
        )
        for item in obj["valid_workers"]:
            self.assertEqual(
                set(item.keys()),
                {"thread_id", "role_kind", "task_unit_id", "request_id"},
            )
        self.assertNotIn("ui_status", obj)

    def test_02_invocation_forms_stdin_file_positional_and_no_writes(self):
        payload = make_payload()
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        result_a = run_gate_bytes(raw)
        self.assertResult(result_a, 0, "pass")
        result_b = run_gate_bytes(raw, ["-"])
        self.assertResult(result_b, 0, "pass")
        result_c = run_gate_bytes(raw, ["--input", "-"])
        self.assertResult(result_c, 0, "pass")
        self.assertEqual(result_a[2], result_b[2])
        self.assertEqual(result_a[2], result_c[2])
        with tempfile.TemporaryDirectory() as tmp:
            valid = Path(tmp) / "valid.json"
            valid.write_bytes(raw)
            before = sorted(os.listdir(tmp))
            obj_file = self.assertResult(
                run_gate_bytes(b"", ["--input", str(valid)], cwd=tmp), 0, "pass"
            )
            obj_pos = self.assertResult(
                run_gate_bytes(b"", [str(valid)], cwd=tmp), 0, "pass"
            )
            self.assertEqual(obj_file["valid_worker_count"], 3)
            self.assertEqual(obj_pos["valid_worker_count"], 3)
            self.assertEqual(sorted(os.listdir(tmp)), before)

    def test_03_optional_ui_status_absent_null_matching_and_supplied_contradiction(self):
        payload = make_payload()
        self.assertResult(run_gate(payload), 0, "pass")

        payload = make_payload()
        payload["roster"][0]["ui_status"] = None
        self.assertResult(run_gate(payload), 0, "pass")

        payload = make_payload()
        payload["roster"][0]["ui_status"] = "running"
        self.assertResult(run_gate(payload), 0, "pass")

        for supplied in ("inactive", "idle", "completed", "paused"):
            payload = make_payload()
            payload["roster"][0]["ui_status"] = supplied
            obj = self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")
            self.assertEqual(obj["excluded"][0]["reason"], "UI_STATUS_CONTRADICTION")

        payload = make_payload()
        payload["roster"][0]["ui_status"] = "bad status"
        self.assertInvalid(run_gate(payload), "INVALID_STATE")

        payload = make_payload()
        payload["roster"][0]["ui_status"] = True
        self.assertInvalid(run_gate(payload), "INVALID_TYPE")

        payload = make_payload()
        payload["roster"][0]["ui_status"] = 1
        self.assertInvalid(run_gate(payload), "JSON_NUMBER_NOT_ALLOWED")

        # Retired entries default to no UI field; explicit non-running UI is fine.
        payload = make_payload()
        payload["roster"].append(
            make_excluded("writer", 4, active_turn=False, ui_status="idle")
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 3)

        # A genuinely supplied contradictory UI value still fails closed.
        payload = make_payload()
        payload["roster"].append(
            make_excluded("writer", 4, active_turn=False, ui_status="running")
        )
        self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")

    # ------------------------------------------------------------------
    # Idle, understaffed, exact diagnostic
    # ------------------------------------------------------------------
    def test_04_idle_zero_work_allowed_and_inactive_excluded(self):
        payload = make_payload(work_state="idle", coordinator_id=None)
        obj = self.assertResult(run_gate(payload), 0, "idle_ok")
        self.assertEqual(obj["valid_worker_count"], 0)
        self.assertIn("IDLE", obj["diagnostic"])

        roster = [
            make_excluded("reviewer", 1, active_turn=True, delegation="working", status="running"),
            make_excluded("coordinator", 2, active_turn=True, delegation="working", status="running"),
            make_excluded("captain", 3, active_turn=True, delegation="working", status="running"),
            make_excluded("writer", 4),
            make_excluded("test", 5, active_turn=False, delegation="none", status="completed"),
            make_excluded(None, 6),
        ]
        obj = self.assertResult(
            run_gate(make_payload(work_state="idle", roster=roster)), 0, "idle_ok"
        )
        self.assertEqual(obj["valid_worker_count"], 0)
        self.assertEqual(obj["excluded_count"], 6)
        self.assertEqual(
            {item["reason"] for item in obj["excluded"]},
            {
                "EXCLUDED_REVIEWER",
                "EXCLUDED_COORDINATOR",
                "EXCLUDED_CAPTAIN",
                "INACTIVE",
                "UNKNOWN_ROLE",
            },
        )

        payload = make_payload(work_state="idle")
        payload["roster"] = [make_worker(1, "writer")]
        self.assertInvalid(run_gate(payload), "IDLE_WITH_ACTIVE_WORKERS")

        payload = make_payload(work_state="idle")
        payload["task_units"] = make_task_units(1)
        self.assertInvalid(run_gate(payload), "IDLE_TASK_UNITS_PRESENT")

        payload = make_payload(work_state="idle")
        payload["grant"] = make_grant()
        self.assertInvalid(run_gate(payload), "INVALID_GRANT")

        payload = make_payload(work_state="idle")
        payload["constraint"] = make_constraint()
        self.assertInvalid(run_gate(payload), "INVALID_CONSTRAINT")

    def test_05_active_understaffed_0_1_2_exact_diagnostic(self):
        self.assertUnderstaffed(
            run_gate(make_payload(roster=[], unit_count=0)), 0
        )
        self.assertUnderstaffed(
            run_gate(make_payload(roster=[], unit_count=3)), 0
        )
        self.assertUnderstaffed(
            run_gate(
                make_payload(
                    roster=[make_worker(1, "writer")],
                    unit_count=3,
                )
            ),
            1,
        )
        self.assertUnderstaffed(
            run_gate(
                make_payload(
                    roster=[make_worker(1, "writer"), make_worker(2, "test")],
                    unit_count=3,
                )
            ),
            2,
        )
        self.assertEqual(
            UNDERSTAFFED_TEMPLATE,
            "SQUAD VIOLATION: <N> real workers < 3. Next: delegate distinct "
            "bounded tasks or ask the human; no product edits.",
        )

    # ------------------------------------------------------------------
    # Excluded roles / inactive entries / role kinds
    # ------------------------------------------------------------------
    def test_06_excluded_roles_retired_completed_planned_never_count_or_pad(self):
        roster = [
            make_worker(1, "writer"),
            make_worker(2, "test"),
            make_worker(3, "audit"),
            make_excluded("reviewer", 4, active_turn=True, delegation="working", status="running"),
            make_excluded("coordinator", 5, active_turn=True, delegation="working", status="running"),
            make_excluded("captain", 6, active_turn=True, delegation="working", status="running"),
            make_excluded("writer", 7),
            make_excluded("test", 8, active_turn=False, delegation="none", status="completed"),
            make_excluded("audit", 9, active_turn=False, delegation="none", status="planned"),
            make_excluded(None, 10),
            make_excluded(
                "writer",
                11,
                thread_id="coord-001",
                active_turn=True,
                delegation="working",
                status="running",
                assignment=None,
            ),
        ]
        obj = self.assertResult(
            run_gate(make_payload(roster=roster, unit_count=3)), 0, "pass"
        )
        self.assertEqual(obj["valid_worker_count"], 3)
        self.assertEqual(obj["excluded_count"], 8)
        reasons = {item["reason"] for item in obj["excluded"]}
        self.assertEqual(
            reasons,
            {
                "EXCLUDED_REVIEWER",
                "EXCLUDED_COORDINATOR",
                "EXCLUDED_CAPTAIN",
                "INACTIVE",
                "UNKNOWN_ROLE",
                "COORDINATOR_ID",
            },
        )

        reviewer_only = [
            make_excluded("reviewer", index, active_turn=True, delegation="working", status="running")
            for index in (1, 2, 3)
        ]
        obj = self.assertUnderstaffed(
            run_gate(make_payload(roster=reviewer_only, unit_count=3)), 0
        )
        self.assertEqual(obj["valid_worker_count"], 0)

        two_plus_reviewer = [
            make_worker(1, "writer"),
            make_worker(2, "test"),
            make_excluded("reviewer", 3, active_turn=True, delegation="working", status="running"),
        ]
        self.assertUnderstaffed(
            run_gate(make_payload(roster=two_plus_reviewer, unit_count=3)), 2
        )

        coord_worker = make_excluded(
            "writer",
            3,
            thread_id="coord-001",
            active_turn=True,
            delegation="working",
            status="running",
            assignment=None,
        )
        self.assertUnderstaffed(
            run_gate(
                make_payload(
                    roster=[make_worker(1, "writer"), make_worker(2, "test"), coord_worker],
                    unit_count=3,
                )
            ),
            2,
        )

    def test_07_roles_writer_test_audit_reviewer_excluded_and_unknown_fail(self):
        self.assertResult(run_gate(make_payload()), 0, "pass")
        for role in ("reviewer", "coordinator", "captain"):
            payload = make_payload()
            payload["roster"][0]["role"] = {"kind": role}
            self.assertInvalid(run_gate(payload), "INVALID_ASSIGNMENT")

        payload = make_payload()
        payload["roster"][0]["role"] = {"kind": "provider-tool"}
        self.assertInvalid(run_gate(payload), "INVALID_ROLE")

        payload = make_payload()
        payload["roster"][0]["role"] = "writer"
        self.assertInvalid(run_gate(payload), "INVALID_TYPE")

        payload = make_payload()
        payload["roster"][0]["role"] = None
        payload["roster"][0]["assignment"] = None
        self.assertInvalid(run_gate(payload), "UNKNOWN_ROLE")

    # ------------------------------------------------------------------
    # Constraint and cap precedence
    # ------------------------------------------------------------------
    def test_08_constraint_below_three_blocks_needs_user_choice_nonzero(self):
        for workers, units in ((0, 0), (1, 3), (2, 3)):
            payload = make_payload(
                roster=make_workers(workers),
                unit_count=units,
                constraint=make_constraint(),
            )
            obj = self.assertResult(run_gate(payload), 2, "blocked_needs_user_choice")
            self.assertEqual(obj["valid_worker_count"], workers)
            self.assertIn("NEEDS USER CHOICE", obj["diagnostic"])
            self.assertNotEqual(obj["status"], "pass")

        original = make_constraint()
        mutations = (
            lambda c: c.__setitem__("kind", "no_three_way_split"),
            lambda c: c.pop("detail"),
            lambda c: c.__setitem__("detail", ""),
            lambda c: c.__setitem__("detail", "TBD"),
            lambda c: c.__setitem__("detail", "   "),
            lambda c: c.__setitem__("extra", "nope"),
        )
        for mutate in mutations:
            payload = make_payload(
                roster=[make_worker(1, "writer"), make_worker(2, "test")],
                unit_count=3,
                constraint=copy.deepcopy(original),
            )
            mutate(payload["constraint"])
            self.assertInvalid(run_gate(payload))

        payload = make_payload(work_state="idle")
        payload["constraint"] = make_constraint()
        self.assertInvalid(run_gate(payload), "INVALID_CONSTRAINT")

    def test_09_constraint_hierarchy_cap_contradiction_and_cap_not_truncated(self):
        payload = make_payload(unit_count=3, constraint=make_constraint())
        self.assertInvalid(run_gate(payload), "CONSTRAINT_CONTRADICTS_ROSTER")

        # Any valid roster inside the inclusive 3..15 band contradicts an
        # explicit no_genuine_three_way_split constraint: invalid_input exit 3.
        for workers in (3, 6, 7, 12, 15):
            payload = make_payload(
                roster=make_workers(workers, roles=MIXED_ROLES),
                unit_count=workers,
                constraint=make_constraint(),
            )
            obj = self.assertInvalid(
                run_gate(payload), "CONSTRAINT_CONTRADICTS_ROSTER"
            )
            self.assertEqual(obj["status"], "invalid_input")
            self.assertNotEqual(obj["status"], "blocked_needs_user_choice")
            self.assertEqual(obj["exit_code"], 3)
            self.assertEqual(obj["next_action"], "fix_input")
            self.assertEqual(obj["valid_worker_count"], 0)

        # 16 valid workers + explicit constraint => cap wins over the
        # constraint contradiction: blocked_cap exit 2, actual count kept.
        for workers in (16,):
            payload = make_payload(
                roster=make_workers(workers, roles=MIXED_ROLES),
                unit_count=workers,
                constraint=make_constraint(),
            )
            obj = self.assertBlockedCap(run_gate(payload), workers)
            self.assertEqual(obj["task_unit_count"], workers)
            self.assertEqual(obj["errors"], [])

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(len(obj["valid_workers"]), 15)
        self.assertEqual(obj["task_unit_count"], 15)

        # 7 now passes inside the 3-15 band; the old frozen cap-6
        # expectation is intentionally removed.
        payload = make_payload(
            roster=make_workers(7, roles=MIXED_ROLES),
            unit_count=7,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 7)
        self.assertEqual(len(obj["valid_workers"]), 7)

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["task_unit_count"], 16)

        # Excluded entries do not pad or truncate the valid worker count.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "reviewer",
                    16,
                    active_turn=True,
                    delegation="working",
                    status="running",
                )
            ],
            unit_count=15,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(obj["excluded_count"], 1)

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "reviewer",
                    16,
                    active_turn=True,
                    delegation="working",
                    status="running",
                ),
                make_excluded(
                    "coordinator",
                    17,
                    active_turn=True,
                    delegation="working",
                    status="running",
                ),
            ],
            unit_count=15,
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

        # 16 valid workers already fills the 16-entry roster bound; adding
        # an excluded entry exceeds arrays and fails as invalid_input before cap.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "reviewer",
                    17,
                    active_turn=True,
                    delegation="working",
                    status="running",
                )
            ],
            unit_count=16,
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

    # ------------------------------------------------------------------
    # Writer default/base branch, worktree, owned paths
    # ------------------------------------------------------------------
    def test_10_writer_requires_default_branch_branch_worktree_source_owned_paths(self):
        cases = []
        cases.append(
            (
                "missing default_branch",
                lambda p: p["roster"][0]["assignment"]["source"].pop("default_branch"),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        for value in ("", "bad branch", "../main", "pending", "none"):
            cases.append(
                (
                    "default_branch=" + repr(value),
                    lambda p, v=value: p["roster"][0]["assignment"]["source"].__setitem__(
                        "default_branch", v
                    ),
                    "INVALID_BRANCH",
                )
            )
        cases.append(
            (
                "base_branch alias unsupported",
                lambda p: p["roster"][0]["assignment"]["source"].__setitem__(
                    "base_branch", "main"
                ),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        cases.append(
            (
                "branch equals default_branch",
                lambda p: p["roster"][0]["assignment"]["source"].__setitem__(
                    "branch", "main"
                ),
                "BRANCH_IS_DEFAULT_BRANCH",
            )
        )
        cases.append(
            (
                "branch casefold equals default_branch",
                lambda p: p["roster"][0]["assignment"]["source"].__setitem__(
                    "branch", "MAIN"
                ),
                "BRANCH_IS_DEFAULT_BRANCH",
            )
        )
        for value in (None, "", "bad branch", "../main", "pending"):
            if value is None:
                cases.append(
                    (
                        "missing branch",
                        lambda p: p["roster"][0]["assignment"]["source"].pop("branch"),
                        "SCHEMA_FIELD_MISMATCH",
                    )
                )
            else:
                cases.append(
                    (
                        "branch=" + repr(value),
                        lambda p, v=value: p["roster"][0]["assignment"]["source"].__setitem__(
                            "branch", v
                        ),
                        "INVALID_BRANCH",
                    )
                )
        cases.append(
            (
                "missing worktree",
                lambda p: p["roster"][0]["assignment"]["source"].pop("worktree"),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        for value in ("relative/wt", "/srv/wt-1/../wt-2", "/srv/project", "/"):
            cases.append(
                (
                    "worktree=" + repr(value),
                    lambda p, v=value: p["roster"][0]["assignment"]["source"].__setitem__(
                        "worktree", v
                    ),
                    "WORKTREE_IS_REPOSITORY"
                    if value == "/srv/project"
                    else "INVALID_PATH",
                )
            )
        cases.append(
            (
                "missing owned_paths",
                lambda p: p["roster"][0]["assignment"]["source"].pop("owned_paths"),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        cases.append(
            (
                "empty owned_paths",
                lambda p: p["roster"][0]["assignment"]["source"].__setitem__(
                    "owned_paths", []
                ),
                "INVALID_SOURCE",
            )
        )
        for value in (
            ["../escape.py"],
            ["/absolute.py"],
            ["src/*.py"],
            ["src/file.py", "src/file.py"],
        ):
            cases.append(
                (
                    "owned_paths=" + repr(value),
                    lambda p, v=value: p["roster"][0]["assignment"]["source"].__setitem__(
                        "owned_paths", v
                    ),
                    None,
                )
            )
        cases.append(
            (
                "missing repository_path",
                lambda p: p["roster"][0]["assignment"]["source"].pop("repository_path"),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        cases.append(
            (
                "readonly source shape for writer",
                lambda p: p["roster"][0]["assignment"].__setitem__(
                    "source",
                    {
                        "repository_path": "/srv/project",
                        "read_paths": ["src/module_1.py"],
                    },
                ),
                "SCHEMA_FIELD_MISMATCH",
            )
        )
        for label, mutate, code in cases:
            payload = make_payload()
            mutate(payload)
            obj = self.assertInvalid(run_gate(payload), code)
            self.assertIsInstance(label, str)

        # No hard-coded `main`: another declared default is valid when
        # the writer branch is distinct from it.
        payload = make_payload()
        source = payload["roster"][0]["assignment"]["source"]
        source["default_branch"] = "develop"
        source["branch"] = "feature-parser"
        self.assertResult(run_gate(payload), 0, "pass")

        payload = make_payload()
        source = payload["roster"][0]["assignment"]["source"]
        source["default_branch"] = "trunk"
        source["branch"] = "trunk"
        self.assertInvalid(run_gate(payload), "BRANCH_IS_DEFAULT_BRANCH")

    def test_11_owned_paths_same_writer_overlap_and_worktree_local_ownership(self):
        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["owned_paths"] = [
            "src",
            "src/file.py",
        ]
        self.assertInvalid(run_gate(payload), "OVERLAPPING_OWNED_PATH")

        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["owned_paths"] = [
            "src",
            "src2",
        ]
        self.assertResult(run_gate(payload), 0, "pass")

        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["owned_paths"] = [
            "src2/file.py",
            "src",
        ]
        self.assertResult(run_gate(payload), 0, "pass")

        # Two writers in declared separate worktrees may own the same
        # repo-relative path because their working directories differ.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        self.assertResult(run_gate(payload), 0, "pass")

        # Same literal worktree cannot be shared, and overlapping paths in
        # that shared namespace fail too.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")
        self.assertIn(
            "OVERLAPPING_OWNED_PATH",
            [entry["code"] for entry in obj["errors"]],
        )

        # Literal shared worktree with non-overlapping files still fails.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_2.py"
        ]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")

        # Separate worktrees cannot share a branch declaration.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["branch"] = "worker-branch-1"
        self.assertInvalid(run_gate(payload), "DUPLICATE_BRANCH")

        # Same path in separate worktrees still cannot fake distinct work with
        # a duplicate goal.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["goal"] = payload["roster"][0]["assignment"]["goal"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_GOAL")

        # Case-sensitive POSIX worktree path matching: distinct declared
        # strings are not case-folded into one ownership namespace.
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/Wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        self.assertResult(run_gate(payload), 0, "pass")

    # ------------------------------------------------------------------
    # Duplicate data / goals / task units
    # ------------------------------------------------------------------
    def test_12_duplicate_ids_requests_goals_task_units_and_task_unit_fields(self):
        payload = make_payload()
        payload["roster"][1]["thread_id"] = payload["roster"][0]["thread_id"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_ID")

        payload = make_payload()
        payload["roster"].append(make_excluded("reviewer", 4, thread_id="thread-001"))
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_ID")

        payload = make_payload()
        payload["roster"][1]["assignment"]["request_id"] = payload["roster"][0]["assignment"]["request_id"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_REQUEST_ID")

        payload = make_payload()
        payload["roster"][1]["assignment"]["goal"] = payload["roster"][0]["assignment"]["goal"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_GOAL")

        payload = make_payload()
        payload["roster"][1]["assignment"]["goal"] = (
            payload["roster"][0]["assignment"]["goal"].upper() + "!"
        )
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_GOAL")

        payload = make_payload()
        payload["roster"][1]["assignment"]["task_unit_id"] = payload["roster"][0]["assignment"]["task_unit_id"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")

        payload = make_payload()
        payload["task_units"][1]["id"] = payload["task_units"][0]["id"]
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT_ID")

        payload = make_payload()
        payload["task_units"][1]["goal"] = (
            payload["task_units"][0]["goal"].upper() + "!"
        )
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_GOAL")

        payload = make_payload()
        payload["task_units"][0]["evidence"] = "extra"
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["roster"][0]["assignment"]["extra"] = "nope"
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

    def test_13_task_unit_coverage_3_to_15_and_insufficient_units(self):
        four_roles = ("writer", "writer", "test", "audit")
        five_roles = ("writer", "writer", "writer", "test", "audit")
        for count, roles in (
            (3, None),
            (4, four_roles),
            (5, five_roles),
            (6, MIXED_ROLES),
            (7, MIXED_ROLES),
            (12, MIXED_ROLES),
            (15, MIXED_ROLES),
        ):
            payload = make_payload(
                roster=make_workers(count, roles=roles),
                unit_count=count,
            )
            obj = self.assertResult(run_gate(payload), 0, "pass")
            self.assertEqual(obj["valid_worker_count"], count)
            self.assertEqual(obj["task_unit_count"], count)
            self.assertEqual(len(obj["valid_workers"]), count)

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["valid_worker_count"], 16)
        self.assertEqual(obj["task_unit_count"], 16)

        payload = make_payload(roster=make_workers(4, roles=four_roles), unit_count=3)
        self.assertInvalid(run_gate(payload), "UNKNOWN_TASK_UNIT")

        payload = make_payload(roster=make_workers(4, roles=four_roles), unit_count=3)
        payload["roster"][3]["assignment"]["task_unit_id"] = "unit-01"
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")

        # 15 workers with only 14 matching units fails as invalid_input
        # (unknown or duplicate unit), not pass or blocked_cap.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=14,
        )
        self.assertInvalid(run_gate(payload), "UNKNOWN_TASK_UNIT")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=14,
        )
        payload["roster"][14]["assignment"]["task_unit_id"] = "unit-01"
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=15,
        )
        self.assertInvalid(run_gate(payload), "UNKNOWN_TASK_UNIT")

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][15]["assignment"]["task_unit_id"] = "unit-01"
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")

        # Extra unused units above the one-per-worker floor are allowed;
        # task-unit arrays up to 16 stay accepted, >16 still reject.
        payload = make_payload(roster=make_workers(3), unit_count=4)
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 3)
        self.assertEqual(obj["task_unit_count"], 4)

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=16,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(obj["task_unit_count"], 16)

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["task_unit_count"], 16)

    # ------------------------------------------------------------------
    # Text acceptance / placeholders / multilingual / types
    # ------------------------------------------------------------------
    def test_14_concise_multilingual_goals_evidence_scopes_allowed_and_placeholders_rejected(self):
        payload = make_payload()
        payload["grant"]["scope"] = "Fix API bug"
        payload["roster"][0]["assignment"]["goal"] = "Fix API bug"
        payload["roster"][1]["assignment"]["goal"] = "Review auth code"
        payload["roster"][2]["assignment"]["goal"] = "修复 API 缺陷"
        payload["roster"][0]["assignment"]["expected_evidence"] = "Run tests"
        payload["roster"][1]["assignment"]["expected_evidence"] = "Check auth"
        payload["roster"][2]["assignment"]["expected_evidence"] = "审核报告"
        payload["task_units"][0]["goal"] = "Fix API bug"
        payload["task_units"][1]["goal"] = "Review auth code"
        payload["task_units"][2]["goal"] = "Исправить ошибку API"
        self.assertResult(run_gate(payload), 0, "pass")

        bad_values = (
            "",
            "   ",
            "TBD",
            "todo",
            "pending",
            "placeholder",
            "foo",
            "garbage",
            "Future task: later phase",
            "Non-goal: something",
            "x" * 241,
            "Fix\x00bug",
            "Fix\nbug",
            "!!!",
        )
        for value in bad_values:
            payload = make_payload()
            payload["roster"][0]["assignment"]["goal"] = value
            self.assertInvalid(run_gate(payload))

        for field in ("goal", "expected_evidence"):
            for value in ("", "   ", "TBD", "foo", "garbage"):
                payload = make_payload()
                payload["task_units"][0][field] = value
                self.assertInvalid(run_gate(payload))

        for value in ("", "   ", "TBD", "foo", "garbage"):
            payload = make_payload()
            payload["grant"]["scope"] = value
            self.assertInvalid(run_gate(payload))

        for value in (123, True, ["Fix API bug"], {"goal": "Fix API bug"}):
            payload = make_payload()
            payload["roster"][0]["assignment"]["goal"] = value
            self.assertInvalid(run_gate(payload))

        for field in ("goal", "expected_evidence"):
            payload = make_payload()
            payload["roster"][1]["assignment"][field] = ""
            self.assertInvalid(run_gate(payload))

    def test_15_schema_types_missing_wrong_booleans_extra_fields_grant_namespace(self):
        for value in ("true", "false", 1, 0, None):
            payload = make_payload()
            payload["roster"][0]["activeTurn"] = value
            self.assertInvalid(run_gate(payload))

        for field, value in (
            ("delegation", ""),
            ("delegation", "Working"),
            ("delegation", "working!"),
            ("delegation", True),
            ("delegation", None),
            ("status", ""),
            ("status", "RUNNING"),
            ("status", 1),
            ("status", True),
            ("status", None),
        ):
            payload = make_payload()
            payload["roster"][0][field] = value
            self.assertInvalid(run_gate(payload))

        for field in ("thread_id", "role", "activeTurn", "delegation", "status", "assignment"):
            payload = make_payload()
            payload["roster"][0].pop(field)
            self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["roster"][0]["title"] = "ignored?"
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["message"] = "not part of schema"
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        for field in ("authorized", "delegation_allowed"):
            for value in (False, "true", 1, 0, None):
                payload = make_payload()
                payload["grant"][field] = value
                self.assertInvalid(run_gate(payload))
            payload = make_payload()
            payload["grant"].pop(field)
            self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["grant"] = None
        self.assertInvalid(run_gate(payload), "INVALID_TYPE")

        payload = make_payload()
        payload["grant"]["extra"] = True
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        for reference in ("", "TBD", "bad ref!", "x" * 161):
            payload = make_payload()
            payload["grant"]["reference"] = reference
            self.assertInvalid(run_gate(payload))

        for namespace in ("", "UPPER", "bad space", "pending", "a", "a" * 65):
            payload = make_payload()
            payload["block_namespace"] = namespace
            self.assertInvalid(run_gate(payload))

        payload = make_payload()
        payload["schema"] = "wrong"
        self.assertInvalid(run_gate(payload), "INVALID_SCHEMA_ID")

        payload = make_payload()
        payload["work_state"] = "done"
        self.assertInvalid(run_gate(payload), "INVALID_WORK_STATE")

        payload = make_payload()
        payload["coordinator_id"] = None
        self.assertInvalid(run_gate(payload), "INVALID_COORDINATOR_ID")

        payload = make_payload()
        payload["coordinator_id"] = "bad id"
        self.assertInvalid(run_gate(payload), "INVALID_ID")

        payload = make_payload()
        payload["roster"][0]["assignment"].pop("expected_evidence")
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["extra"] = "nope"
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

    # ------------------------------------------------------------------
    # Liveness / inactive assignment / unknown metadata / readonly audit
    # ------------------------------------------------------------------
    def test_16_liveness_without_ui_retired_not_counted_mixed_fails_and_inactive_assignment(self):
        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "test"),
                make_excluded("writer", 3, assignment=None),
                make_excluded("test", 4, active_turn=False, delegation="none", status="completed"),
                make_excluded("audit", 5, active_turn=False, delegation="none", status="planned"),
            ],
            unit_count=3,
        )
        obj = self.assertUnderstaffed(run_gate(payload), 2)
        self.assertEqual(obj["excluded_count"], 3)
        self.assertEqual({item["reason"] for item in obj["excluded"]}, {"INACTIVE"})

        for field, value in (
            ("status", "completed"),
            ("delegation", "idle"),
        ):
            payload = make_payload()
            payload["roster"][0][field] = value
            self.assertInvalid(run_gate(payload), "INCONSISTENT_LIVENESS")

        for active_turn, delegation, status in (
            (False, "working", "running"),
            (True, "working", "completed"),
            (False, "none", "running"),
        ):
            payload = make_payload()
            payload["roster"][0]["activeTurn"] = active_turn
            payload["roster"][0]["delegation"] = delegation
            payload["roster"][0]["status"] = status
            self.assertInvalid(run_gate(payload), "INCONSISTENT_LIVENESS")

        # Inactive countable entries must use assignment:null.
        for role in ("writer", "test", "audit"):
            payload = make_payload()
            payload["roster"][0] = make_worker(1, role)
            payload["roster"][0]["activeTurn"] = False
            payload["roster"][0]["delegation"] = "none"
            payload["roster"][0]["status"] = "retired"
            self.assertInvalid(run_gate(payload), "INACTIVE_WITH_ASSIGNMENT")

    def test_17_unknown_metadata_unknown_task_unit_readonly_audit_objective_evidence(self):
        payload = make_payload()
        payload["roster"][0]["assignment"] = None
        self.assertInvalid(run_gate(payload), "UNKNOWN_METADATA")

        payload = make_payload()
        payload["roster"][0]["assignment"]["task_unit_id"] = "unit-99"
        self.assertInvalid(run_gate(payload), "UNKNOWN_TASK_UNIT")

        payload = make_payload()
        payload["roster"][0]["assignment"]["stage"] = "unknown"
        self.assertInvalid(run_gate(payload), "PLACEHOLDER_STAGE")

        payload = make_payload()
        payload["roster"][0]["assignment"]["stage"] = ""
        self.assertInvalid(run_gate(payload), "INVALID_STAGE")

        # Valid read-only audit can inspect a writer-owned source path under
        # a distinct request/goal/evidence; it is not a write collision.
        payload = make_payload()
        payload["roster"][2]["assignment"]["request_id"] = "req-audit-8791"
        payload["roster"][2]["assignment"]["goal"] = "Review auth code"
        payload["roster"][2]["assignment"]["expected_evidence"] = "Check auth"
        payload["roster"][2]["assignment"]["source"]["read_paths"] = [
            "src/module_1.py"
        ]
        self.assertResult(run_gate(payload), 0, "pass")

        for mutation in (
            lambda p: p["roster"][2]["assignment"].pop("goal"),
            lambda p: p["roster"][2]["assignment"].pop("expected_evidence"),
            lambda p: p["roster"][2]["assignment"].__setitem__("goal", ""),
            lambda p: p["roster"][2]["assignment"].__setitem__("goal", "TBD"),
            lambda p: p["roster"][2]["assignment"].__setitem__("expected_evidence", ""),
            lambda p: p["roster"][2]["assignment"].__setitem__("expected_evidence", "foo"),
            lambda p: p["roster"][2]["assignment"]["source"].pop("read_paths"),
            lambda p: p["roster"][2]["assignment"]["source"].__setitem__("read_paths", []),
            lambda p: p["roster"][2]["assignment"].__setitem__(
                "source",
                make_source("writer", 3),
            ),
            lambda p: p["roster"][1]["assignment"].pop("expected_evidence"),
            lambda p: p["roster"][1]["assignment"].__setitem__("goal", ""),
        ):
            payload = make_payload()
            mutation(payload)
            self.assertInvalid(run_gate(payload))

    def test_18_idle_coordinator_and_namespace_validation(self):
        payload = make_payload(work_state="idle", coordinator_id="coord-001")
        self.assertResult(run_gate(payload), 0, "idle_ok")

        payload = make_payload(work_state="idle", coordinator_id=None)
        self.assertResult(run_gate(payload), 0, "idle_ok")

        payload = make_payload(work_state="idle")
        payload["coordinator_id"] = "pending"
        self.assertInvalid(run_gate(payload), "PLACEHOLDER_ID")

        payload = make_payload(work_state="idle")
        payload.pop("coordinator_id")
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload(work_state="idle")
        payload["block_namespace"] = "BadSpace"
        self.assertInvalid(run_gate(payload), "INVALID_BLOCK_NAMESPACE")

    # ------------------------------------------------------------------
    # Strict JSON / bounded input / file restrictions
    # ------------------------------------------------------------------
    def test_19_json_duplicates_nan_infinity_numbers_utf8_depth_nodes_and_redaction(self):
        raw = json.dumps(make_payload(), separators=(",", ":")).encode("utf-8")
        schema_fragment = b'"schema":"ultraswarmit.roster_gate.v1"'
        duplicate_top = raw.replace(
            schema_fragment, schema_fragment + b"," + schema_fragment, 1
        )
        self.assertInvalid(run_gate_bytes(duplicate_top), "DUPLICATE_JSON_KEY")

        duplicate_nested = raw.replace(
            b'"activeTurn":true', b'"activeTurn":true,"activeTurn":true', 1
        )
        self.assertInvalid(run_gate_bytes(duplicate_nested), "DUPLICATE_JSON_KEY")

        for constant in (b"NaN", b"Infinity", b"-Infinity"):
            broken = raw.replace(b'"authorized":true', b'"authorized":' + constant, 1)
            self.assertInvalid(run_gate_bytes(broken), "JSON_CONSTANT_NOT_ALLOWED")

        for number in (b"1", b"0", b"1.5", b"-2"):
            broken = raw.replace(b'"authorized":true', b'"authorized":' + number, 1)
            self.assertInvalid(run_gate_bytes(broken), "JSON_NUMBER_NOT_ALLOWED")

        self.assertInvalid(run_gate_bytes(b"{bad json"), "MALFORMED_JSON")
        self.assertInvalid(run_gate_bytes(b"[]"), "INVALID_TYPE")
        self.assertInvalid(run_gate_bytes(b"null"), "INVALID_TYPE")
        self.assertInvalid(run_gate_bytes(b'{"schema":"\xff"}'), "INVALID_UTF8")

        deep = b"[" * 20 + b"]" * 20
        self.assertInvalid(run_gate_bytes(deep), "INPUT_TOO_COMPLEX")

        wide = b"[" + b",".join([b'""'] * 4100) + b"]"
        self.assertLess(len(wide), MAX_INPUT_BYTES)
        self.assertInvalid(run_gate_bytes(wide), "INPUT_TOO_COMPLEX")

        marker = b"SECRET_MARKER_7c1"
        secret_malformed = b'{"secret":"' + marker + b'"'
        result = run_gate_bytes(secret_malformed)
        obj = self.assertInvalid(result, "MALFORMED_JSON")
        self.assertNotIn(marker, result[2])
        self.assertNotIn(marker, result[3])
        self.assertNotIn(marker, json.dumps(obj).encode("utf-8"))

    def test_20_exact_64k_bounds_oversize_file_stdin_and_file_types(self):
        raw = json.dumps(make_payload(), separators=(",", ":")).encode("utf-8")
        self.assertLess(len(raw), MAX_INPUT_BYTES)
        exact = raw + b" " * (MAX_INPUT_BYTES - len(raw))
        self.assertEqual(len(exact), MAX_INPUT_BYTES)
        obj = self.assertResult(run_gate_bytes(exact), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 3)
        oversize = exact + b" "
        self.assertEqual(len(oversize), MAX_INPUT_BYTES + 1)
        self.assertInvalid(run_gate_bytes(oversize), "INPUT_TOO_LARGE")

        with tempfile.TemporaryDirectory() as tmp:
            exact_file = Path(tmp) / "exact.json"
            exact_file.write_bytes(exact)
            oversize_file = Path(tmp) / "oversize.json"
            oversize_file.write_bytes(oversize)
            bad_file = Path(tmp) / "bad.json"
            bad_file.write_bytes(b"{not-json")
            utf8_file = Path(tmp) / "utf8.json"
            utf8_file.write_bytes(b'{"schema":"\xff"}')
            directory = Path(tmp) / "directory"
            directory.mkdir()
            missing = Path(tmp) / "missing.json"

            self.assertResult(
                run_gate_bytes(b"", ["--input", str(exact_file)], cwd=tmp),
                0,
                "pass",
            )
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(oversize_file)], cwd=tmp),
                "INPUT_TOO_LARGE",
            )
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(missing)], cwd=tmp),
                "FILE_OPEN_REJECTED",
            )
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(directory)], cwd=tmp),
                "UNSUPPORTED_FILE_TYPE",
            )
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(bad_file)], cwd=tmp),
                "MALFORMED_JSON",
            )
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(utf8_file)], cwd=tmp),
                "INVALID_UTF8",
            )

        with tempfile.TemporaryDirectory() as tmp:
            valid = Path(tmp) / "valid.json"
            valid.write_bytes(raw)
            before = sorted(os.listdir(tmp))
            self.assertResult(
                run_gate_bytes(b"", ["--input", str(valid)], cwd=tmp), 0, "pass"
            )
            self.assertEqual(sorted(os.listdir(tmp)), before)

    def test_21_symlink_input_rejected_or_explicit_skip(self):
        if not hasattr(os, "symlink"):
            self.skipTest("OS symlink creation unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            valid = Path(tmp) / "valid.json"
            valid.write_bytes(json.dumps(make_payload(), separators=(",", ":")).encode("utf-8"))
            symlink = Path(tmp) / "link.json"
            try:
                os.symlink(valid, symlink)
            except (AttributeError, NotImplementedError, OSError) as exc:
                self.skipTest("OS symlink creation unavailable: " + repr(exc))
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(symlink)], cwd=tmp),
                "SYMLINK_REJECTED",
            )
            broken = Path(tmp) / "broken.json"
            try:
                os.symlink(Path(tmp) / "missing.json", broken)
            except (AttributeError, NotImplementedError, OSError) as exc:
                self.skipTest("OS broken-symlink creation unavailable: " + repr(exc))
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(broken)], cwd=tmp),
                "SYMLINK_REJECTED",
            )

    def test_22_fifo_input_rejected_or_explicit_skip(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("OS FIFO creation unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "fifo"
            try:
                os.mkfifo(fifo)
            except OSError as exc:
                self.skipTest("OS FIFO creation unavailable: " + repr(exc))
            self.assertInvalid(
                run_gate_bytes(b"", ["--input", str(fifo)], cwd=tmp),
                "UNSUPPORTED_FILE_TYPE",
            )

    def test_23_cli_usage_unknown_flags_help_duplicate_input_and_extra_args(self):
        raw = json.dumps(make_payload(), separators=(",", ":")).encode("utf-8")
        cases = [
            ["--help"],
            ["--unknown"],
            ["-x"],
            ["--input"],
            ["--input", "a", "--input", "b"],
            ["--input", ""],
            ["a", "b"],
            ["--input", "a", "extra"],
            ["--"],
        ]
        for argv in cases:
            obj = self.assertInvalid(run_gate_bytes(raw, argv), "USAGE")
            self.assertEqual(obj["errors"][0]["code"], "USAGE")

    # ------------------------------------------------------------------
    # Output bounds / redaction / determinism / static / all statuses
    # ------------------------------------------------------------------
    def test_24_output_bounded_deterministic_redacted(self):
        marker = "SECRET_MARKER_7c1"
        auth_marker = "OWNERREFMARKER7c1"
        payload = make_payload()
        payload["grant"]["reference"] = auth_marker
        payload["grant"]["scope"] = "Implement parser module " + marker + " behavior"
        for index, worker in enumerate(payload["roster"], 1):
            worker["assignment"]["goal"] = (
                "Deliver parser " + marker + " slice " + str(index)
            )
            worker["assignment"]["expected_evidence"] = (
                "Unittest evidence " + marker + " slice " + str(index)
            )
        for index, unit in enumerate(payload["task_units"], 1):
            unit["goal"] = "Implement parser " + marker + " task " + str(index)
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        first = run_gate_bytes(raw)
        second = run_gate_bytes(raw)
        obj = self.assertResult(first, 0, "pass")
        self.assertEqual(first[2], second[2])
        self.assertLessEqual(len(first[2]), MAX_OUTPUT_BYTES)
        self.assertNotIn(marker.encode("utf-8"), first[2])
        self.assertNotIn(auth_marker.encode("utf-8"), first[2])
        self.assertNotIn(b"Traceback", first[2])
        self.assertEqual(first[3], b"")
        self.assertEqual(obj["valid_worker_count"], 3)
        for item in obj["valid_workers"]:
            self.assertEqual(
                set(item.keys()),
                {"thread_id", "role_kind", "task_unit_id", "request_id"},
            )

        invalid = copy.deepcopy(payload)
        invalid["message"] = "PRIVATE_MESSAGE_" + marker
        result = run_gate(invalid)
        self.assertInvalid(result, "SCHEMA_FIELD_MISMATCH")
        self.assertNotIn(marker.encode("utf-8"), result[2])
        self.assertNotIn(b"PRIVATE_MESSAGE_", result[2])
        self.assertNotIn(marker.encode("utf-8"), result[3])

    def test_25_static_safety_only_allowed_imports_and_readonly_operations(self):
        source = SCRIPT.read_text(encoding="utf-8")
        tree = ast.parse(source)
        allowed_imports = {"json", "os", "re", "stat", "sys"}
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
        self.assertEqual(imported, allowed_imports)

        forbidden_names = {
            "eval",
            "exec",
            "compile",
            "__import__",
            "open",
            "input",
            "breakpoint",
        }
        forbidden_attrs = {
            "environ",
            "getenv",
            "putenv",
            "unsetenv",
            "system",
            "popen",
            "fork",
            "forkpty",
            "spawnl",
            "spawnv",
            "spawnlp",
            "spawnvp",
            "execl",
            "execv",
            "execle",
            "execve",
            "remove",
            "unlink",
            "rename",
            "replace",
            "mkdir",
            "makedirs",
            "rmdir",
            "removedirs",
            "chmod",
            "chown",
            "symlink",
            "link",
            "truncate",
            "socket",
            "urlopen",
            "request",
            "connect",
            "Popen",
            "run",
            "call",
            "check_call",
            "check_output",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.While):
                self.fail("helper must use only bounded finite for/if iteration")
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, forbidden_names)
                if isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, forbidden_attrs)
                    if node.func.attr == "write":
                        self._assert_stdout_write(node.func)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, forbidden_attrs)
            if isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
                self.fail("helper must not use async/await")
        self.assertNotIn("subprocess", source)
        self.assertNotIn("urllib", source)
        self.assertNotIn("http.client", source)
        self.assertNotIn("os.environ", source)
        self.assertNotIn("socket", source)
        self.assertNotIn("requests", source)

    def _assert_stdout_write(self, func):
        node = func
        attrs = []
        while isinstance(node, ast.Attribute):
            attrs.append(node.attr)
            node = node.value
        self.assertIsInstance(node, ast.Name)
        self.assertEqual(node.id, "sys")
        self.assertEqual(list(reversed(attrs)), ["stdout", "buffer", "write"])

    def test_26_all_outcomes_fields_native_rc_mapping_and_redaction(self):
        scenarios = [
            ("pass", run_gate(make_payload())),
            ("idle_ok", run_gate(make_payload(work_state="idle", coordinator_id=None))),
            (
                "blocked_understaffed",
                run_gate(
                    make_payload(
                        roster=[make_worker(1, "writer")],
                        unit_count=3,
                    )
                ),
            ),
            (
                "blocked_needs_user_choice",
                run_gate(
                    make_payload(
                        roster=make_workers(2),
                        unit_count=3,
                        constraint=make_constraint(),
                    )
                ),
            ),
            (
                "blocked_cap",
                run_gate(
                    make_payload(
                        roster=make_workers(16, roles=MIXED_ROLES),
                        unit_count=16,
                    )
                ),
            ),
            ("invalid_input", run_gate_bytes(b"{bad")),
        ]
        for expected_status, result in scenarios:
            obj = self.assertResult(
                result, EXIT_FOR_STATUS[expected_status], expected_status
            )
            self.assertEqual(obj["exit_code"], result[0])
            self.assertEqual(
                obj["product_editing_allowed_by_schema"],
                expected_status == "pass",
            )
            self.assertLessEqual(len(result[2]), MAX_OUTPUT_BYTES)
            self.assertTrue(result[2].endswith(b"\n"))
            self.assertEqual(result[3], b"")
            self.assertNotIn(b"Traceback", result[2])
        self.assertEqual(EXIT_FOR_STATUS["invalid_input"], 3)
        self.assertEqual(EXIT_FOR_STATUS["blocked_cap"], 2)
        self.assertEqual(EXIT_FOR_STATUS["blocked_needs_user_choice"], 2)
        self.assertEqual(EXIT_FOR_STATUS["blocked_understaffed"], 2)
        self.assertEqual(EXIT_FOR_STATUS["pass"], 0)
        self.assertEqual(EXIT_FOR_STATUS["idle_ok"], 0)
        self.assertEqual(MIN_WORKERS, 3)
        self.assertEqual(MAX_WORKERS, 15)
        self.assertEqual(MIN_TASK_UNITS, 3)
        self.assertEqual(MAX_ROSTER_ENTRIES, 16)
        self.assertEqual(MAX_TASK_UNITS, 16)
        self.assertEqual(
            NEXT_FOR_STATUS,
            {
                "pass": "proceed",
                "idle_ok": "idle",
                "blocked_understaffed": "delegate_distinct_tasks_or_ask_human",
                "blocked_needs_user_choice": "ask_human_clarification",
                "blocked_cap": "reduce_to_at_most_15",
                "invalid_input": "fix_input",
            },
        )

    def test_27_caps_bounds_and_no_truncation_by_excluded_entries(self):
        # 15 valid workers + 1 excluded reviewer fills the 16-entry roster
        # bound and still passes without truncation or padding.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "reviewer",
                    16,
                    active_turn=True,
                    delegation="working",
                    status="running",
                ),
            ],
            unit_count=15,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(len(obj["valid_workers"]), 15)
        self.assertEqual(obj["excluded_count"], 1)
        self.assertEqual(obj["task_unit_count"], 15)

        payload = make_payload(
            roster=make_workers(14, roles=MIXED_ROLES)
            + [
                make_excluded("writer", 15),
                make_excluded(
                    "reviewer",
                    16,
                    active_turn=True,
                    delegation="working",
                    status="running",
                ),
            ],
            unit_count=14,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 14)
        self.assertEqual(len(obj["valid_workers"]), 14)
        self.assertEqual(obj["excluded_count"], 2)

        # 16 roster / task-unit entries are allowed; 17 reject before cap.
        payload = make_payload(
            roster=make_workers(13, roles=MIXED_ROLES)
            + [
                make_excluded("reviewer", 14, active_turn=True, delegation="working", status="running"),
                make_excluded("coordinator", 15, active_turn=True, delegation="working", status="running"),
                make_excluded("writer", 16),
            ],
            unit_count=13,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 13)
        self.assertEqual(obj["excluded_count"], 3)

        payload = make_payload(
            roster=make_workers(12, roles=MIXED_ROLES)
            + [
                make_excluded("reviewer", 13, active_turn=True, delegation="working", status="running"),
                make_excluded("coordinator", 14, active_turn=True, delegation="working", status="running"),
                make_excluded("writer", 15),
                make_excluded(None, 16),
            ],
            unit_count=12,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 12)
        self.assertEqual(obj["excluded_count"], 4)

        # 16 valid workers already fills the 16-entry roster bound; any extra
        # excluded entry exceeds arrays and fails invalid_input before cap.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES)
            + [
                make_excluded("writer", 17),
            ],
            unit_count=16,
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

        payload = make_payload(
            roster=make_workers(17, roles=MIXED_ROLES),
            unit_count=16,
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

        payload = make_payload()
        payload["roster"] = [
            make_excluded("reviewer", index) for index in range(1, 18)
        ]
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

        payload = make_payload()
        payload["task_units"] = make_task_units(17)
        self.assertInvalid(run_gate(payload), "TOO_MANY_TASK_UNITS")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            task_units=make_task_units(17),
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_TASK_UNITS")

    def test_28_path_and_list_bounds_fail_closed(self):
        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["owned_paths"] = [
            "src/file_" + str(index) + ".py" for index in range(1, 18)
        ]
        self.assertInvalid(run_gate(payload), "INVALID_SOURCE")

        payload = make_payload()
        payload["roster"][0]["assignment"]["source"]["owned_paths"] = ["a" * 257]
        self.assertInvalid(run_gate(payload), "INVALID_PATH")

        payload = make_payload()
        payload["roster"][1]["assignment"]["source"]["read_paths"] = [
            "tests/file_" + str(index) + ".py" for index in range(1, 18)
        ]
        self.assertInvalid(run_gate(payload), "INVALID_SOURCE")

        payload = make_payload()
        payload["roster"][2]["assignment"]["source"].pop("repository_path")
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload()
        payload["roster"][2]["assignment"]["source"]["read_paths"] = ["a" * 257]
        self.assertInvalid(run_gate(payload), "INVALID_PATH")

    def test_29_explicit_observed_records_normalization_is_test_api_not_rpc(self):
        """Explicit caller normalization from read_thread-like observations.

        The normalizer below is local test input construction; it is not a
        River RPC, hidden bridge, or authority inference.  It drops titles and
        message fields and carries only actual observed fields plus assignment
        metadata.  No ui_status is invented when observations lack it.
        """
        observed_records = []
        for index, role in ((1, "writer"), (2, "test"), (3, "audit")):
            worker = make_worker(index, role)
            worker["title"] = "observed title ignored"
            worker["message"] = "raw private message dropped"
            observed_records.append(worker)

        def explicit_normalize(records, grant, coordinator_id, block_namespace, task_units):
            normalized_roster = []
            for record in records:
                entry = {
                    "thread_id": record["thread_id"],
                    "role": record["role"],
                    "activeTurn": record["activeTurn"],
                    "delegation": record["delegation"],
                    "status": record["status"],
                    "assignment": (
                        copy.deepcopy(record["assignment"])
                        if record["assignment"] is not None
                        else None
                    ),
                }
                if "ui_status" in record and record["ui_status"] is not None:
                    entry["ui_status"] = record["ui_status"]
                normalized_roster.append(entry)
            return {
                "schema": SCHEMA,
                "work_state": "active",
                "grant": copy.deepcopy(grant),
                "coordinator_id": coordinator_id,
                "block_namespace": block_namespace,
                "constraint": None,
                "task_units": copy.deepcopy(task_units),
                "roster": normalized_roster,
            }

        payload = explicit_normalize(
            observed_records,
            make_grant(),
            "coord-001",
            "squad-gate-fixture",
            make_task_units(3),
        )
        for entry in payload["roster"]:
            self.assertEqual(
                set(entry.keys()),
                {"thread_id", "role", "activeTurn", "delegation", "status", "assignment"},
            )
            self.assertNotIn("ui_status", entry)
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 3)

    # ------------------------------------------------------------------
    # Min3/max15 policy contract: boundaries, exclusions, strictness
    # ------------------------------------------------------------------
    def test_30_live_policy_min3_max15_boundary_3_through_16_exact_native_exit(self):
        for count in range(MIN_WORKERS, MAX_WORKERS + 1):
            payload = make_payload(
                roster=make_workers(count, roles=MIXED_ROLES),
                unit_count=count,
            )
            result = run_gate(payload)
            obj = self.assertResult(result, 0, "pass")
            self.assertEqual(result[0], 0)
            self.assertEqual(obj["valid_worker_count"], count)
            self.assertEqual(len(obj["valid_workers"]), count)
            self.assertEqual(obj["task_unit_count"], count)
            self.assertEqual(obj["next_action"], "proceed")
            self.assertIs(obj["product_editing_allowed_by_schema"], True)
            self.assertNotIn("SQUAD VIOLATION", obj["diagnostic"])
            self.assertNotIn("NEEDS USER CHOICE", obj["diagnostic"])

        # 7 is explicitly inside the 3-15 band now.
        payload = make_payload(
            roster=make_workers(7, roles=MIXED_ROLES),
            unit_count=7,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 7)

        # 15 distinct all-writer workers with distinct branches, worktrees,
        # and owned paths pass; fixture distinctness is asserted directly.
        roster_15 = make_workers(15, roles=("writer",))
        branches = [w["assignment"]["source"]["branch"] for w in roster_15]
        worktrees = [w["assignment"]["source"]["worktree"] for w in roster_15]
        owned = [
            path
            for w in roster_15
            for path in w["assignment"]["source"]["owned_paths"]
        ]
        self.assertEqual(len(set(branches)), 15)
        self.assertEqual(len(set(worktrees)), 15)
        self.assertEqual(len(set(owned)), 15)
        payload = make_payload(roster=roster_15, unit_count=15)
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(len(obj["valid_workers"]), 15)

        # Default writer/test/audit mix at 15: read-only test/audit workers
        # have distinct read_paths and no shared writer ownership collision.
        roster_mixed = make_workers(15)
        test_reads = [
            w["assignment"]["source"]["read_paths"]
            for w in roster_mixed
            if w["role"]["kind"] == "test"
        ]
        audit_reads = [
            w["assignment"]["source"]["read_paths"]
            for w in roster_mixed
            if w["role"]["kind"] == "audit"
        ]
        self.assertEqual(len(test_reads), 5)
        self.assertEqual(len(audit_reads), 5)
        self.assertEqual(
            len({path for paths in test_reads for path in paths}), 5
        )
        self.assertEqual(
            len({path for paths in audit_reads for path in paths}), 5
        )
        payload = make_payload(roster=roster_mixed, unit_count=15)
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)

        # 16 valid workers with 16 distinct matching units: native exit 2,
        # status blocked_cap, actual count 16, clear cap diagnostic.
        for roles in (MIXED_ROLES, ("writer",), None):
            payload = make_payload(
                roster=make_workers(16, roles=roles),
                unit_count=16,
            )
            result = run_gate(payload)
            obj = self.assertBlockedCap(result, 16)
            self.assertEqual(result[0], 2)
            self.assertEqual(obj["status"], "blocked_cap")
            self.assertEqual(obj["exit_code"], 2)
            self.assertEqual(obj["valid_worker_count"], 16)
            self.assertEqual(len(obj["valid_workers"]), 16)
            self.assertEqual(obj["task_unit_count"], 16)
            self.assertEqual(obj["next_action"], "reduce_to_at_most_15")
            self.assertIn("16", obj["diagnostic"])
            self.assertIn("> 15", obj["diagnostic"])
            self.assertIn("at most 15", obj["diagnostic"])
            self.assertNotIn("> 6", obj["diagnostic"])
            self.assertNotIn("at most 6", obj["diagnostic"])
            self.assertNotIn("> 12", obj["diagnostic"])
            self.assertNotIn("at most 12", obj["diagnostic"])

    def test_31_precedence_error_before_cap_constraint_and_understaffed_idle(self):
        # 15 + constraint -> invalid_input exit 3, not blocked_cap/pass.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
            constraint=make_constraint(),
        )
        obj = self.assertInvalid(
            run_gate(payload), "CONSTRAINT_CONTRADICTS_ROSTER"
        )
        self.assertEqual(obj["status"], "invalid_input")
        self.assertEqual(obj["exit_code"], 3)
        self.assertEqual(obj["next_action"], "fix_input")

        # 7 + constraint -> same contradiction (7 is inside 3-15 now).
        payload = make_payload(
            roster=make_workers(7, roles=MIXED_ROLES),
            unit_count=7,
            constraint=make_constraint(),
        )
        self.assertInvalid(run_gate(payload), "CONSTRAINT_CONTRADICTS_ROSTER")

        # 16 + constraint -> cap wins; constraint is not reported as invalid.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
            constraint=make_constraint(),
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["errors"], [])
        self.assertEqual(obj["next_action"], "reduce_to_at_most_15")

        # Schema/evaluation errors fail before cap precedence: an invalid
        # 16th worker produces invalid_input exit 3, not blocked_cap.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        payload["roster"][15]["assignment"]["task_unit_id"] = "unit-01"
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")
        self.assertEqual(obj["exit_code"], 3)

        payload = make_payload(
            roster=make_workers(16, roles=("writer",)),
            unit_count=16,
        )
        payload["roster"][15]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][15]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")
        self.assertIn(
            "OVERLAPPING_OWNED_PATH",
            [entry["code"] for entry in obj["errors"]],
        )

        # Understaffed 0/1/2 and legitimate idle 0 remain unchanged.
        self.assertUnderstaffed(
            run_gate(make_payload(roster=[], unit_count=0)), 0
        )
        self.assertUnderstaffed(
            run_gate(
                make_payload(
                    roster=[make_worker(1, "writer")],
                    unit_count=3,
                )
            ),
            1,
        )
        self.assertUnderstaffed(
            run_gate(
                make_payload(
                    roster=[make_worker(1, "writer"), make_worker(2, "test")],
                    unit_count=3,
                )
            ),
            2,
        )
        payload = make_payload(work_state="idle", coordinator_id=None)
        obj = self.assertResult(run_gate(payload), 0, "idle_ok")
        self.assertEqual(obj["valid_worker_count"], 0)

    def test_32_mixed_exclusions_precise_counts_at_roster_bounds(self):
        reviewer = make_excluded(
            "reviewer",
            16,
            thread_id="aux-016",
            active_turn=True,
            delegation="working",
            status="running",
        )
        coordinator = make_excluded(
            "coordinator",
            16,
            thread_id="aux-017",
            active_turn=True,
            delegation="working",
            status="running",
        )
        retired_writer = make_excluded("writer", 16, thread_id="aux-018")
        coordinator_id_writer = make_excluded(
            "writer",
            16,
            thread_id="coord-001",
            active_turn=True,
            delegation="working",
            status="running",
            assignment=None,
        )

        # 12 valid + 4 excluded = max 16 roster entries, still pass.
        payload = make_payload(
            roster=make_workers(12, roles=MIXED_ROLES)
            + [reviewer, coordinator, retired_writer, coordinator_id_writer],
            unit_count=12,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 12)
        self.assertEqual(len(obj["valid_workers"]), 12)
        self.assertEqual(obj["task_unit_count"], 12)
        self.assertEqual(obj["excluded_count"], 4)
        self.assertEqual(
            {item["reason"] for item in obj["excluded"]},
            {
                "EXCLUDED_REVIEWER",
                "EXCLUDED_COORDINATOR",
                "INACTIVE",
                "COORDINATOR_ID",
            },
        )
        self.assertEqual(
            {item["thread_id"] for item in obj["valid_workers"]},
            {"thread-" + str(index).zfill(3) for index in range(1, 13)},
        )

        # 13 valid + 3 excluded = 16 entries: 13 now passes inside 3-15 and
        # reports excluded entries precisely without truncation.
        payload = make_payload(
            roster=make_workers(13, roles=MIXED_ROLES)
            + [reviewer, coordinator, retired_writer],
            unit_count=13,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 13)
        self.assertEqual(len(obj["valid_workers"]), 13)
        self.assertEqual(obj["task_unit_count"], 13)
        self.assertEqual(obj["excluded_count"], 3)
        self.assertEqual(
            {item["reason"] for item in obj["excluded"]},
            {"EXCLUDED_REVIEWER", "EXCLUDED_COORDINATOR", "INACTIVE"},
        )

        # Single exclusion kinds never pad 15 valid workers into a cap breach.
        single_exclusions = (
            (
                make_excluded(
                    "reviewer", 16, active_turn=True, delegation="working", status="running"
                ),
                "EXCLUDED_REVIEWER",
            ),
            (
                make_excluded(
                    "coordinator", 16, active_turn=True, delegation="working", status="running"
                ),
                "EXCLUDED_COORDINATOR",
            ),
            (
                make_excluded(
                    "captain", 16, active_turn=True, delegation="working", status="running"
                ),
                "EXCLUDED_CAPTAIN",
            ),
            (make_excluded("writer", 16), "INACTIVE"),
            (make_excluded(None, 16), "UNKNOWN_ROLE"),
            (
                make_excluded(
                    "writer",
                    16,
                    thread_id="coord-001",
                    active_turn=True,
                    delegation="working",
                    status="running",
                    assignment=None,
                ),
                "COORDINATOR_ID",
            ),
            (
                make_excluded(
                    "reviewer", 16, active_turn=False, delegation="none", status="retired"
                ),
                "EXCLUDED_REVIEWER",
            ),
        )
        for exclusion, expected_reason in single_exclusions:
            payload = make_payload(
                roster=make_workers(15, roles=MIXED_ROLES) + [exclusion],
                unit_count=15,
            )
            obj = self.assertResult(run_gate(payload), 0, "pass")
            self.assertEqual(obj["valid_worker_count"], 15)
            self.assertEqual(obj["valid_workers"][0]["thread_id"], "thread-001")
            self.assertEqual(obj["excluded_count"], 1)
            self.assertEqual(obj["excluded"][0]["reason"], expected_reason)
            self.assertEqual(obj["next_action"], "proceed")

        # 16 valid + one reviewer exceeds the 16-entry roster bound and fails
        # invalid_input before cap, never pass or blocked_cap.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "reviewer", 17, active_turn=True, delegation="working", status="running"
                )
            ],
            unit_count=16,
        )
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

    def test_33_adversarial_types_booleans_numbers_duplicate_keys_and_forged_15_16(self):
        def payload15():
            return make_payload(
                roster=make_workers(15, roles=MIXED_ROLES),
                unit_count=15,
            )

        # Malformed/wrong types at the 15-worker boundary fail closed.
        mutations = (
            ("activeTurn string", lambda p: p["roster"][14].__setitem__("activeTurn", "true")),
            ("activeTurn list", lambda p: p["roster"][14].__setitem__("activeTurn", [])),
            ("role string", lambda p: p["roster"][14].__setitem__("role", "writer")),
            ("role kind bool", lambda p: p["roster"][14]["role"].__setitem__("kind", True)),
            ("role kind list", lambda p: p["roster"][14]["role"].__setitem__("kind", ["writer"])),
            ("delegation bool", lambda p: p["roster"][14].__setitem__("delegation", True)),
            ("status bool", lambda p: p["roster"][14].__setitem__("status", False)),
            ("thread_id bool", lambda p: p["roster"][14].__setitem__("thread_id", True)),
            ("assignment list", lambda p: p["roster"][14].__setitem__("assignment", [])),
            ("source string", lambda p: p["roster"][14]["assignment"].__setitem__("source", "bad")),
            (
                "owned_paths string",
                lambda p: p["roster"][9]["assignment"]["source"].__setitem__(
                    "owned_paths", "src/module_10.py"
                ),
            ),
            (
                "read_paths string",
                lambda p: p["roster"][2]["assignment"]["source"].__setitem__(
                    "read_paths", "tests/check_3.py"
                ),
            ),
            ("roster object", lambda p: p.__setitem__("roster", {"thread-001": "worker"})),
            ("task_units object", lambda p: p.__setitem__("task_units", {"unit-01": "goal"})),
            ("grant bool", lambda p: p.__setitem__("grant", True)),
            ("constraint bool", lambda p: p.__setitem__("constraint", True)),
        )
        for label, mutate in mutations:
            with self.subTest(label=label):
                payload = payload15()
                mutate(payload)
                self.assertInvalid(run_gate(payload), "INVALID_TYPE")

        # Actual JSON booleans are accepted only where schema requires bool;
        # false grant booleans fail as INVALID_GRANT.
        payload = payload15()
        payload["roster"][0]["activeTurn"] = False
        payload["roster"][0]["delegation"] = "none"
        payload["roster"][0]["status"] = "retired"
        payload["roster"][0]["assignment"] = None
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 14)
        self.assertEqual(obj["excluded_count"], 1)
        self.assertEqual(obj["excluded"][0]["reason"], "INACTIVE")

        for field in ("authorized", "delegation_allowed"):
            payload = payload15()
            payload["grant"][field] = False
            self.assertInvalid(run_gate(payload), "INVALID_GRANT")

        # All JSON numbers and nonfinite constants fail even at 15/16.
        raw15 = json.dumps(payload15(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        number_cases = (
            (b'"activeTurn":true', b'"activeTurn":1'),
            (b'"authorized":true', b'"authorized":1.5'),
            (b'"thread_id":"thread-001"', b'"thread_id":42'),
            (b'"branch":"worker-branch-1"', b'"branch":-3'),
        )
        for original, replacement in number_cases:
            with self.subTest(number=original):
                self.assertIn(original, raw15)
                self.assertInvalid(
                    run_gate_bytes(raw15.replace(original, replacement, 1)),
                    "JSON_NUMBER_NOT_ALLOWED",
                )
        for constant in (b"NaN", b"Infinity", b"-Infinity"):
            broken = raw15.replace(
                b'"activeTurn":true', b'"activeTurn":' + constant, 1
            )
            self.assertInvalid(run_gate_bytes(broken), "JSON_CONSTANT_NOT_ALLOWED")
        self.assertInvalid(run_gate_bytes(raw15[:-1]), "MALFORMED_JSON")

        duplicate_cases = (
            (
                b'"schema":"ultraswarmit.roster_gate.v1"',
                b'"schema":"ultraswarmit.roster_gate.v1","schema":"ultraswarmit.roster_gate.v1"',
            ),
            (b'"activeTurn":true', b'"activeTurn":true,"activeTurn":true'),
            (
                b'"task_unit_id":"unit-01"',
                b'"task_unit_id":"unit-01","task_unit_id":"unit-01"',
            ),
            (
                b'"branch":"worker-branch-1"',
                b'"branch":"worker-branch-1","branch":"worker-branch-1"',
            ),
            (b'"id":"unit-01"', b'"id":"unit-01","id":"unit-01"'),
            (b'"kind":"writer"', b'"kind":"writer","kind":"writer"'),
        )
        for original, duplicate in duplicate_cases:
            with self.subTest(duplicate=original):
                self.assertIn(original, raw15)
                self.assertInvalid(
                    run_gate_bytes(raw15.replace(original, duplicate, 1)),
                    "DUPLICATE_JSON_KEY",
                )

        # Forged/inconsistent 16th entries and mixed liveness fail closed as
        # invalid_input exit 3, never blocked_cap or pass.
        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["status"] = "completed"
        obj = self.assertInvalid(run_gate(payload), "INCONSISTENT_LIVENESS")
        self.assertEqual(obj["status"], "invalid_input")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["thread_id"] = "thread-001"
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKER_ID")

        payload = payload15()
        payload["roster"].append(
            make_excluded(
                None,
                16,
                active_turn=True,
                delegation="working",
                status="running",
                assignment=None,
            )
        )
        self.assertInvalid(run_gate(payload), "UNKNOWN_ROLE")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        self.assertInvalid(run_gate(payload), "UNKNOWN_TASK_UNIT")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["assignment"]["task_unit_id"] = "unit-01"
        self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["assignment"]["source"]["branch"] = "worker-branch-1"
        self.assertInvalid(run_gate(payload), "DUPLICATE_BRANCH")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][15]["assignment"]["source"]["owned_paths"] = [
            "src/module_16.py"
        ]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")

        payload = payload15()
        payload["roster"].append(make_worker(16, "writer"))
        payload["task_units"] = make_task_units(16)
        payload["roster"][15]["ui_status"] = "idle"
        self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")

        payload = payload15()
        payload["roster"].append(
            make_excluded(
                "writer",
                16,
                active_turn=False,
                delegation="none",
                status="retired",
                ui_status="running",
            )
        )
        self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")

    def test_34_ownership_worktree_branch_path_boundaries_at_15_and_16(self):
        # 16 all-writer workers with distinct branches/worktrees/paths still
        # fail only on cap (blocked_cap count 16).
        payload = make_payload(
            roster=make_workers(16, roles=("writer",)),
            unit_count=16,
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["task_unit_count"], 16)

        # 15 writers with distinct ownership pass.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)

        # 15 writers: shared branch across distinct worktrees fails.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][1]["assignment"]["source"]["branch"] = "worker-branch-1"
        self.assertInvalid(run_gate(payload), "DUPLICATE_BRANCH")

        # 15 writers: same literal worktree fails even with non-overlapping
        # owned files.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_2.py"
        ]
        self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")

        # 15 writers: same worktree + overlapping owned path reports both.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")
        self.assertIn(
            "OVERLAPPING_OWNED_PATH",
            [entry["code"] for entry in obj["errors"]],
        )

        # 15 writers: same repo-relative owned path in separate worktrees is
        # allowed because ownership is worktree-local.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)

        # Nested overlapping owned paths within one writer fail.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][14]["assignment"]["source"]["owned_paths"] = [
            "src/module_15.py",
            "src/module_15.py/nested.py",
        ]
        self.assertInvalid(run_gate(payload), "OVERLAPPING_OWNED_PATH")

        # 16 writers with a collision fail as invalid_input before cap.
        payload = make_payload(
            roster=make_workers(16, roles=("writer",)),
            unit_count=16,
        )
        payload["roster"][15]["assignment"]["source"]["branch"] = "worker-branch-1"
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_BRANCH")
        self.assertEqual(obj["status"], "invalid_input")

        # Branch equal to default branch (casefold) fails at boundary.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][0]["assignment"]["source"]["branch"] = "MAIN"
        self.assertInvalid(run_gate(payload), "BRANCH_IS_DEFAULT_BRANCH")

        # Worktree equal repository_path fails.
        payload = make_payload(
            roster=make_workers(15, roles=("writer",)),
            unit_count=15,
        )
        payload["roster"][0]["assignment"]["source"]["worktree"] = "/srv/project"
        self.assertInvalid(run_gate(payload), "WORKTREE_IS_REPOSITORY")

        # Path traversal, wildcard, absolute, empty, duplicate, and 17-path
        # list failures at the 15-worker boundary.
        for paths, code in (
            (["../escape.py"], "INVALID_PATH"),
            (["/absolute.py"], "INVALID_PATH"),
            (["src/*.py"], "INVALID_PATH"),
            ([], "INVALID_SOURCE"),
            (
                ["src/module_15.py", "src/module_15.py"],
                "DUPLICATE_PATH_IN_SOURCE",
            ),
            (
                ["src/file_" + str(index) + ".py" for index in range(1, 18)],
                "INVALID_SOURCE",
            ),
        ):
            with self.subTest(paths=paths):
                payload = make_payload(
                    roster=make_workers(15, roles=("writer",)),
                    unit_count=15,
                )
                payload["roster"][14]["assignment"]["source"][
                    "owned_paths"
                ] = list(paths)
                self.assertInvalid(run_gate(payload), code)

        # Read-only test/audit boundaries at 15 workers: duplicate or empty
        # read_paths fail, and role/source-shape swaps fail closed.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][2]["assignment"]["source"]["read_paths"] = [
            "tests/check_3.py",
            "tests/check_3.py",
        ]
        self.assertInvalid(run_gate(payload), "DUPLICATE_PATH_IN_SOURCE")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][2]["assignment"]["source"]["read_paths"] = []
        self.assertInvalid(run_gate(payload), "INVALID_SOURCE")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][2]["assignment"]["source"] = make_source("writer", 3)
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][9]["assignment"]["source"] = make_source("test", 10)
        self.assertInvalid(run_gate(payload), "SCHEMA_FIELD_MISMATCH")

    def test_35_idle_sixteen_excluded_and_cap_output_bounds(self):
        roster = [make_excluded("reviewer", index) for index in range(1, 17)]
        payload = make_payload(
            work_state="idle", coordinator_id=None, roster=roster
        )
        obj = self.assertResult(run_gate(payload), 0, "idle_ok")
        self.assertEqual(obj["valid_worker_count"], 0)
        self.assertEqual(obj["excluded_count"], 16)
        self.assertEqual(obj["task_unit_count"], 0)
        self.assertIn("IDLE", obj["diagnostic"])

        payload = make_payload(work_state="idle", coordinator_id=None)
        payload["roster"] = [
            make_excluded("reviewer", index) for index in range(1, 18)
        ]
        self.assertInvalid(run_gate(payload), "TOO_MANY_ROSTER_ENTRIES")

        # 16 valid workers / 16 units at max arrays -> blocked_cap count 16,
        # all IDs bounded, deterministic output.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        first = run_gate(payload)
        obj = self.assertBlockedCap(first, 16)
        self.assertEqual(obj["task_unit_count"], 16)
        self.assertEqual(len(obj["valid_workers"]), 16)
        self.assertNotIn(b"Traceback", first[2])
        raw = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        second = run_gate_bytes(raw)
        self.assertResult(second, 2, "blocked_cap")
        self.assertEqual(first[2], second[2])

    def test_36_optional_ui_status_semantics_at_15_and_16(self):
        # Absent/null/matching ui_status is not required or inferred at 15.
        for ui_status in (_UNSET, None, "running"):
            payload = make_payload(
                roster=make_workers(15, roles=MIXED_ROLES),
                unit_count=15,
            )
            if ui_status is not _UNSET:
                payload["roster"][0]["ui_status"] = ui_status
            obj = self.assertResult(run_gate(payload), 0, "pass")
            self.assertEqual(obj["valid_worker_count"], 15)

        # Explicit contradiction on any active worker fails closed at 15.
        for ui_status in ("inactive", "idle", "completed", "paused"):
            payload = make_payload(
                roster=make_workers(15, roles=MIXED_ROLES),
                unit_count=15,
            )
            payload["roster"][14]["ui_status"] = ui_status
            obj = self.assertInvalid(
                run_gate(payload), "UI_STATUS_CONTRADICTION"
            )
            self.assertEqual(
                [entry["reason"] for entry in obj["excluded"]],
                ["UI_STATUS_CONTRADICTION"],
            )

        # Inactive excluded entries may carry non-running ui_status; a
        # supplied "running" contradiction fails closed.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "writer",
                    16,
                    active_turn=False,
                    delegation="none",
                    status="retired",
                    ui_status="idle",
                )
            ],
            unit_count=15,
        )
        obj = self.assertResult(run_gate(payload), 0, "pass")
        self.assertEqual(obj["valid_worker_count"], 15)
        self.assertEqual(obj["excluded_count"], 1)
        self.assertEqual(obj["excluded"][0]["reason"], "INACTIVE")

        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES)
            + [
                make_excluded(
                    "writer",
                    16,
                    active_turn=False,
                    delegation="none",
                    status="retired",
                    ui_status="running",
                )
            ],
            unit_count=15,
        )
        self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")

        # 16 with consistent ui_status remains blocked_cap; a supplied
        # contradiction at 16 fails as invalid_input before cap.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        payload["roster"][15]["ui_status"] = "running"
        obj = self.assertBlockedCap(run_gate(payload), 16)
        self.assertEqual(obj["excluded_count"], 0)

        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        payload["roster"][15]["ui_status"] = "paused"
        obj = self.assertInvalid(run_gate(payload), "UI_STATUS_CONTRADICTION")
        self.assertEqual(obj["status"], "invalid_input")

        # Type strictness for optional ui_status at the 15-worker boundary.
        for value, code in (
            (True, "INVALID_TYPE"),
            ("bad status", "INVALID_STATE"),
        ):
            payload = make_payload(
                roster=make_workers(15, roles=MIXED_ROLES),
                unit_count=15,
            )
            payload["roster"][0]["ui_status"] = value
            self.assertInvalid(run_gate(payload), code)
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
        )
        payload["roster"][0]["ui_status"] = 1
        self.assertInvalid(run_gate(payload), "JSON_NUMBER_NOT_ALLOWED")

    def test_37_product_editing_allowed_by_schema_true_only_for_pass_3_to_15(self):
        for count in range(MIN_WORKERS, MAX_WORKERS + 1):
            payload = make_payload(
                roster=make_workers(count, roles=MIXED_ROLES),
                unit_count=count,
            )
            obj = self.assertResult(run_gate(payload), 0, "pass")
            self.assertEqual(obj["status"], "pass")
            self.assertEqual(obj["valid_worker_count"], count)
            self.assertEqual(obj["task_unit_count"], count)
            self.assertEqual(obj["exit_code"], 0)
            self.assertEqual(obj["next_action"], "proceed")
            self.assertIn("product_editing_allowed_by_schema", obj)
            self.assertIs(type(obj["product_editing_allowed_by_schema"]), bool)
            self.assertIs(obj["product_editing_allowed_by_schema"], True)
            self.assertEqual(obj["min_workers"], 3)
            self.assertEqual(obj["max_workers"], 15)

        for count in (MIN_WORKERS, MAX_WORKERS):
            raw = json.dumps(
                make_payload(
                    roster=make_workers(count, roles=MIXED_ROLES),
                    unit_count=count,
                ),
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            obj = self.assertResult(run_gate_bytes(raw), 0, "pass")
            self.assertIn("product_editing_allowed_by_schema", obj)
            self.assertIs(type(obj["product_editing_allowed_by_schema"]), bool)
            self.assertIs(obj["product_editing_allowed_by_schema"], True)
            self.assertEqual(obj["valid_worker_count"], count)

    def test_38_product_editing_allowed_by_schema_false_all_non_pass_outcomes(self):
        expected_policy = {
            "min_workers": MIN_WORKERS,
            "max_workers": MAX_WORKERS,
            "min_task_units": MIN_TASK_UNITS,
        }

        def assert_flag_false(obj):
            self.assertIn("product_editing_allowed_by_schema", obj)
            self.assertIs(type(obj["product_editing_allowed_by_schema"]), bool)
            self.assertIs(obj["product_editing_allowed_by_schema"], False)
            self.assertEqual(obj["schema"], RESULT_SCHEMA)
            self.assertEqual(obj["proof_scope"], PROOF_SCOPE)
            self.assertEqual(set(obj.keys()), set(RESULT_KEYS))
            self.assertEqual(obj["min_workers"], MIN_WORKERS)
            self.assertEqual(obj["max_workers"], MAX_WORKERS)
            self.assertEqual(obj["min_task_units"], MIN_TASK_UNITS)
            self.assertEqual(obj["policy"], expected_policy)
            for entry in obj["errors"]:
                self.assertIn("code", entry)

        def error_codes(obj):
            return [entry["code"] for entry in obj["errors"]]

        # idle_ok with zero valid workers: flag false, old fields preserved.
        obj = self.assertResult(
            run_gate(make_payload(work_state="idle", coordinator_id=None)),
            0,
            "idle_ok",
        )
        assert_flag_false(obj)
        self.assertEqual(obj["valid_worker_count"], 0)
        self.assertEqual(obj["task_unit_count"], 0)
        self.assertEqual(obj["excluded_count"], 0)
        self.assertEqual(obj["errors"], [])
        self.assertEqual(obj["next_action"], "idle")
        self.assertIn("IDLE", obj["diagnostic"])

        # blocked_understaffed 0/1/2: exact numerical diagnostic preserved.
        for count, units in ((0, 0), (1, 3), (2, 3)):
            payload = make_payload(
                roster=make_workers(count, roles=MIXED_ROLES),
                unit_count=units,
            )
            obj = self.assertUnderstaffed(run_gate(payload), count)
            assert_flag_false(obj)
            expected = (
                "SQUAD VIOLATION: "
                + str(count)
                + " real workers < 3. Next: delegate distinct bounded tasks or ask the human; no product edits."
            )
            self.assertEqual(obj["diagnostic"], expected)
            self.assertEqual(obj["diagnostic"].count("SQUAD VIOLATION:"), 1)
            self.assertEqual(obj["valid_worker_count"], count)
            self.assertEqual(obj["errors"], [])
            self.assertEqual(
                obj["next_action"], "delegate_distinct_tasks_or_ask_human"
            )

        # blocked_needs_user_choice below minimum with a typed constraint.
        for count, units in ((0, 0), (1, 3), (2, 3)):
            payload = make_payload(
                roster=make_workers(count, roles=MIXED_ROLES),
                unit_count=units,
                constraint=make_constraint(),
            )
            obj = self.assertResult(
                run_gate(payload), 2, "blocked_needs_user_choice"
            )
            assert_flag_false(obj)
            self.assertEqual(obj["valid_worker_count"], count)
            self.assertEqual(obj["errors"], [])
            self.assertIn("NEEDS USER CHOICE", obj["diagnostic"])
            self.assertEqual(obj["next_action"], "ask_human_clarification")

        # blocked_cap at 16: flag false, actual count 16 never truncated.
        payload = make_payload(
            roster=make_workers(16, roles=MIXED_ROLES),
            unit_count=16,
        )
        obj = self.assertBlockedCap(run_gate(payload), 16)
        assert_flag_false(obj)
        self.assertEqual(obj["valid_worker_count"], 16)
        self.assertEqual(len(obj["valid_workers"]), 16)
        self.assertEqual(obj["task_unit_count"], 16)
        self.assertEqual(obj["excluded_count"], 0)
        self.assertEqual(obj["errors"], [])
        self.assertEqual(obj["next_action"], "reduce_to_at_most_15")
        self.assertIn("16", obj["diagnostic"])
        self.assertIn("> 15", obj["diagnostic"])
        self.assertIn("at most 15", obj["diagnostic"])
        self.assertNotIn("> 12", obj["diagnostic"])
        self.assertNotIn("at most 12", obj["diagnostic"])

        # invalid_input: malformed JSON and malformed schema.
        obj = self.assertInvalid(run_gate_bytes(b"{bad"), "MALFORMED_JSON")
        assert_flag_false(obj)
        self.assertEqual(error_codes(obj), ["MALFORMED_JSON"])

        payload = make_payload()
        payload["schema"] = "wrong"
        obj = self.assertInvalid(run_gate(payload), "INVALID_SCHEMA_ID")
        assert_flag_false(obj)
        self.assertEqual(error_codes(obj), ["INVALID_SCHEMA_ID"])

        # invalid_input: constraint contradiction at 15 with the valid band.
        payload = make_payload(
            roster=make_workers(15, roles=MIXED_ROLES),
            unit_count=15,
            constraint=make_constraint(),
        )
        obj = self.assertInvalid(
            run_gate(payload), "CONSTRAINT_CONTRADICTS_ROSTER"
        )
        assert_flag_false(obj)
        self.assertIn("CONSTRAINT_CONTRADICTS_ROSTER", error_codes(obj))
        self.assertEqual(obj["exit_code"], 3)
        self.assertEqual(obj["next_action"], "fix_input")

        # invalid_input: wrong types and wrong booleans.
        payload = make_payload()
        payload["roster"][0]["activeTurn"] = "true"
        obj = self.assertInvalid(run_gate(payload), "INVALID_TYPE")
        assert_flag_false(obj)
        self.assertIn("INVALID_TYPE", error_codes(obj))

        payload = make_payload()
        payload["grant"]["authorized"] = False
        obj = self.assertInvalid(run_gate(payload), "INVALID_GRANT")
        assert_flag_false(obj)
        self.assertIn("INVALID_GRANT", error_codes(obj))

        # invalid_input: duplicate task unit and ownership/worktree collision.
        payload = make_payload()
        payload["roster"][1]["assignment"]["task_unit_id"] = "unit-01"
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_TASK_UNIT")
        assert_flag_false(obj)
        self.assertIn("DUPLICATE_TASK_UNIT", error_codes(obj))

        payload = make_payload(
            roster=[
                make_worker(1, "writer"),
                make_worker(2, "writer"),
                make_worker(3, "test"),
            ],
            unit_count=3,
        )
        payload["roster"][1]["assignment"]["source"]["worktree"] = "/srv/wt-1"
        payload["roster"][1]["assignment"]["source"]["owned_paths"] = [
            "src/module_1.py"
        ]
        obj = self.assertInvalid(run_gate(payload), "DUPLICATE_WORKTREE")
        assert_flag_false(obj)
        self.assertIn("DUPLICATE_WORKTREE", error_codes(obj))
        self.assertIn("OVERLAPPING_OWNED_PATH", error_codes(obj))

        # invalid_input: strict JSON duplicate keys, numbers, NaN/Infinity.
        raw = json.dumps(
            make_payload(), ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        schema_fragment = b'"schema":"ultraswarmit.roster_gate.v1"'
        duplicate_key = raw.replace(
            schema_fragment,
            schema_fragment + b"," + schema_fragment,
            1,
        )
        obj = self.assertInvalid(
            run_gate_bytes(duplicate_key), "DUPLICATE_JSON_KEY"
        )
        assert_flag_false(obj)
        self.assertIn("DUPLICATE_JSON_KEY", error_codes(obj))

        for number in (b"1", b"0", b"1.5"):
            broken = raw.replace(
                b'"authorized":true', b'"authorized":' + number, 1
            )
            obj = self.assertInvalid(
                run_gate_bytes(broken), "JSON_NUMBER_NOT_ALLOWED"
            )
            assert_flag_false(obj)
            self.assertIn("JSON_NUMBER_NOT_ALLOWED", error_codes(obj))

        for constant in (b"NaN", b"Infinity", b"-Infinity"):
            broken = raw.replace(
                b'"authorized":true', b'"authorized":' + constant, 1
            )
            obj = self.assertInvalid(
                run_gate_bytes(broken), "JSON_CONSTANT_NOT_ALLOWED"
            )
            assert_flag_false(obj)
            self.assertIn("JSON_CONSTANT_NOT_ALLOWED", error_codes(obj))


if __name__ == "__main__":
    unittest.main(verbosity=2)
