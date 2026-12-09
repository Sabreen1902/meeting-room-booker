#!/usr/bin/env python3
"""
Agentic SDLC orchestrator for the Meeting Room Booker brownfield app.

Feature delivered by this pipeline: "Room Capacity Filter & Display".

Pipeline (a Human-in-the-Loop y/n checkpoint follows EVERY phase):

  1. Requirement Analysis      -> artifacts/problem-spec.md
  2. Architecture Review       -> artifacts/architecture.md
  3. Low-Level Design          -> artifacts/design.md
  4. Implementation Planning   -> artifacts/plan.md
  5. Code Generation           -> backend + frontend + test edits
  6. Code Review & Token Check -> artifacts/code-review.md
  7. QA & Testing              -> artifacts/test-report.md
  8. Deployment & Docs Sync    -> README.md, AGENTIC_WORKFLOW.md, local smoke test

How the "agents" run
  * Phases 1-4 and 6 produce documents. Without --agent-cmd they are rendered
    from built-in templates driven by a live scan of the codebase (offline,
    deterministic). With --agent-cmd (or $AGENT_CMD) the prompt is piped to that
    shell command's stdin and its stdout becomes the artifact, e.g.
        python agent_orchestrator.py --agent-cmd "my-llm-cli --stdin"
  * Phase 5 is deterministic by design: anchored, idempotent, reversible text
    patches. Each anchor must match exactly once, otherwise the phase fails
    instead of guessing. Originals are backed up and restored if you reject
    the phase.
  * Phases 7-8 run real tools (pytest, npm build, uvicorn smoke test).
  * Phase 1 also creates a Jira issue (REST API v3) and writes its key into
    artifacts/problem-spec.md. Credentials come ONLY from the environment (or from a
    git-ignored .env file in the project root; real environment variables win):
        JIRA_EMAIL=you@example.com
        JIRA_API_TOKEN=<api token>
    Defaults: site sabreenn192.atlassian.net, project KAN, type Task (override with
    --jira-domain / --jira-project / --jira-issue-type). A key already present in
    problem-spec.md is reused so re-runs never create duplicates
    (--new-jira-issue forces a new one, --skip-jira disables the step).

Usage
  python agent_orchestrator.py                  # interactive, human gates
  python agent_orchestrator.py --start-at 5     # resume from phase 5
  python agent_orchestrator.py --auto-approve   # CI only: skips human gates
  python agent_orchestrator.py --root <copy>    # run against another checkout

Exit codes: 0 success, 1 pipeline failed/aborted, 2 usage/preflight error.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

FEATURE_NAME = "Room Capacity Filter & Display"
DEFAULT_CAPACITY = 10
MAX_RETRIES_PER_PHASE = 3
JIRA_DOMAIN = "sabreenn192.atlassian.net"
JIRA_PROJECT_KEY = "KAN"
JIRA_ISSUE_TYPE = "Task"
JIRA_TIMEOUT_SECONDS = 30
PROMPT_TOKEN_BUDGET = 6000
DIFF_LINE_BUDGET = 150

FEATURE_SPEC = """\
Feature: Room Capacity Filter & Display
1. Backend (FastAPI + SQLAlchemy)
   - Room.capacity is an integer column with a default of 10.
   - Pydantic: RoomCreate (capacity defaults to 10, 1..100) and a new RoomResponse.
   - GET /rooms/available accepts optional `min_capacity: int` and only returns
     available rooms whose capacity >= min_capacity (in addition to attendees).
2. Frontend (React + Vite)
   - Booking form: let users filter rooms by minimum capacity.
   - Calendar grid: show room capacity clearly in each room header.
3. Tests (pytest): a test for filtering /rooms/available by min_capacity.
"""

FILES = {
    "models": "backend/app/models.py",
    "schemas": "backend/app/schemas.py",
    "main": "backend/app/main.py",
    "tests": "backend/tests/test_bookings.py",
    "booking": "frontend/src/Booking.jsx",
    "calendar": "frontend/src/Calendar.jsx",
    "readme": "README.md",
    "workflow": "AGENTIC_WORKFLOW.md",
}

ARTIFACT_FILES = {
    1: "problem-spec.md",
    2: "architecture.md",
    3: "design.md",
    4: "plan.md",
    6: "code-review.md",
    7: "test-report.md",
}


# --------------------------------------------------------------------------- #
# Errors, context, small helpers
# --------------------------------------------------------------------------- #
class PipelineError(Exception):
    """A phase could not complete."""


class PatchError(PipelineError):
    """A code patch anchor was missing or ambiguous."""


class AgentError(PipelineError):
    """The external agent command failed."""


@dataclass
class PhaseResult:
    ok: bool
    summary: str
    files: list[Path] = field(default_factory=list)


@dataclass
class Context:
    root: Path
    agent_cmd: Optional[str] = None
    auto_approve: bool = False
    archive: bool = True
    skip_build: bool = False
    skip_smoke: bool = False
    jira_base_url: str = f"https://{JIRA_DOMAIN}"
    jira_project: str = JIRA_PROJECT_KEY
    jira_issue_type: str = JIRA_ISSUE_TYPE
    skip_jira: bool = False
    new_jira_issue: bool = False
    jira_key: Optional[str] = None
    jira_url: Optional[str] = None
    run_id: str = field(default_factory=lambda: dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    ledger: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    results: dict[int, PhaseResult] = field(default_factory=dict)

    @property
    def artifacts(self) -> Path:
        return self.root / "artifacts"

    @property
    def backups(self) -> Path:
        return self.artifacts / ".backup" / self.run_id

    @property
    def backend(self) -> Path:
        return self.root / "backend"

    def path(self, key: str) -> Path:
        return self.root / FILES[key]


def log(message: str = "") -> None:
    print(message, flush=True)


def load_dotenv(path: Path) -> list[str]:
    """Load KEY=VALUE lines into os.environ without overriding non-empty variables."""
    loaded: list[str] = []
    if not path.is_file():
        return loaded
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and value and not os.environ.get(key):
            os.environ[key] = value
            loaded.append(key)
    return loaded


def banner(number: int, name: str) -> None:
    log()
    log("=" * 72)
    log(f"PHASE {number}/8 - {name}")
    log("=" * 72)


def estimate_tokens(text: str) -> int:
    # ~4 characters per token is a good-enough heuristic for budgeting.
    return math.ceil(len(text) / 4)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def write_artifact(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text.rstrip() + "\n")


def run_cmd(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s: {' '.join(cmd)}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


# --------------------------------------------------------------------------- #
# Codebase scan (grounds every document in what the code actually contains)
# --------------------------------------------------------------------------- #
def scan_codebase(ctx: Context) -> dict[str, bool]:
    models = read_text(ctx.path("models"))
    schemas = read_text(ctx.path("schemas"))
    main = read_text(ctx.path("main"))
    booking = read_text(ctx.path("booking"))
    calendar = read_text(ctx.path("calendar"))
    tests = read_text(ctx.path("tests"))
    return {
        "model_capacity": bool(re.search(r"capacity\s*=\s*Column\(Integer", models)),
        "model_default": "default=DEFAULT_ROOM_CAPACITY" in models,
        "schema_create_capacity": "capacity" in schemas and "class RoomCreate" in schemas,
        "schema_default": "Field(default=DEFAULT_ROOM_CAPACITY" in schemas,
        "schema_response": "class RoomResponse" in schemas,
        "api_min_capacity": "min_capacity" in main,
        "api_response_models": "response_model=list[RoomResponse]" in main,
        "ui_filter": "minCapacity" in booking,
        "ui_header_capacity": "room.capacity" in calendar,
        "ui_header_clear": "seats" in calendar,
        "test_min_capacity": "def test_available_rooms_min_capacity" in tests,
    }


def status(flag: bool) -> str:
    return "Done" if flag else "To do"


# --------------------------------------------------------------------------- #
# Agent invocation + token ledger
# --------------------------------------------------------------------------- #
def run_agent(ctx: Context, phase: int, role: str, prompt: str,
              fallback: Callable[[], str]) -> str:
    mode = "external-agent" if ctx.agent_cmd else "local-template"
    prompt_tokens = estimate_tokens(prompt)

    if prompt_tokens > PROMPT_TOKEN_BUDGET:
        log(f"  [warn] {role} prompt is ~{prompt_tokens} tokens (budget {PROMPT_TOKEN_BUDGET})")

    if ctx.agent_cmd:
        log(f"  [agent] {role}: sending ~{prompt_tokens} tokens to external agent")
        try:
            proc = subprocess.run(
                ctx.agent_cmd, input=prompt, shell=True, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=900,
            )
        except subprocess.TimeoutExpired as exc:
            raise AgentError(f"{role}: agent command timed out") from exc
        if proc.returncode != 0 or not proc.stdout.strip():
            raise AgentError(
                f"{role}: agent exited {proc.returncode}: {(proc.stderr or '').strip()[:500]}"
            )
        output = proc.stdout
    else:
        log(f"  [agent] {role}: rendering from local template (~{prompt_tokens} prompt tokens)")
        output = fallback()

    ctx.ledger.append({
        "phase": phase, "role": role, "mode": mode,
        "prompt_tokens": prompt_tokens, "output_tokens": estimate_tokens(output),
    })
    return output


def build_prompt(role: str, task: str, inputs: dict[str, str], facts: dict[str, bool],
                 feedback: str) -> str:
    # Only the previous artifact(s) are included, never the whole repo.
    parts = [
        f"You are the {role} in an agentic SDLC pipeline for a FastAPI + React app.",
        "Respond with the Markdown document only, no preamble.",
        f"\n## Feature specification\n{FEATURE_SPEC}",
        "\n## Codebase facts (live scan)\n"
        + "\n".join(f"- {key}: {value}" for key, value in facts.items()),
        f"\n## Your task\n{task}",
    ]
    for name, content in inputs.items():
        parts.append(f"\n## Input artifact: {name}\n{content}")
    if feedback:
        parts.append(f"\n## Human reviewer feedback to address\n{feedback}")
    return "\n".join(parts)


def feedback_section(feedback: str) -> str:
    if not feedback:
        return ""
    return f"\n## Reviewer feedback incorporated\n\n> {feedback}\n"


def generate_document(ctx: Context, phase: int, role: str, task: str,
                      input_names: list[str], template: Callable[[], str],
                      feedback: str) -> PhaseResult:
    facts = scan_codebase(ctx)
    inputs = {name: read_text(ctx.artifacts / name) for name in input_names}
    prompt = build_prompt(role, task, inputs, facts, feedback)
    text = run_agent(ctx, phase, role, prompt, template)
    target = ctx.artifacts / ARTIFACT_FILES[phase]
    write_artifact(target, text)
    rel = target.relative_to(ctx.root)
    return PhaseResult(True, f"Wrote {rel} ({len(text.splitlines())} lines)", [target])


# --------------------------------------------------------------------------- #
# Jira integration (Phase 1)
# --------------------------------------------------------------------------- #
JIRA_LINE_PREFIX = "**Jira ticket:**"


def jira_credentials() -> tuple[str, str]:
    email = os.environ.get("JIRA_EMAIL", "").strip()
    token = os.environ.get("JIRA_API_TOKEN", "").strip()
    missing = [name for name, value in (("JIRA_EMAIL", email), ("JIRA_API_TOKEN", token)) if not value]
    if missing:
        raise PipelineError(
            f"Missing Jira credential(s): {', '.join(missing)}. Set them as environment variables "
            "or in the .env file in the project root (never in code). Create a token at "
            "https://id.atlassian.com/manage-profile/security/api-tokens. "
            "Use --skip-jira to run without Jira."
        )
    return email, token


def jira_check_base_url(base_url: str) -> str:
    base_url = base_url.strip().rstrip("/")
    scheme, _, rest = base_url.partition("://")
    host = rest.split("/", 1)[0].split(":", 1)[0]
    # Credentials are only ever sent over TLS (plain HTTP is allowed to loopback for tests).
    if scheme != "https" and host not in ("127.0.0.1", "localhost"):
        raise PipelineError(f"Refusing to send Jira credentials over non-HTTPS URL: {base_url}")
    return base_url


def jira_description(text: str) -> dict:
    """Atlassian Document Format body (required by the v3 REST API)."""
    paragraphs = [
        {"type": "paragraph", "content": [{"type": "text", "text": line.rstrip()}]}
        for line in text.splitlines() if line.strip()
    ]
    return {"version": 1, "type": "doc", "content": paragraphs}


def jira_error_detail(body: str) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:300]
    parts = list(data.get("errorMessages", []))
    parts += [f"{field}: {message}" for field, message in data.get("errors", {}).items()]
    return "; ".join(parts)[:300] or body.strip()[:300]


def jira_create_issue(ctx: Context) -> tuple[str, str]:
    """POST /rest/api/3/issue and return (key, browse_url). Never logs credentials."""
    email, token = jira_credentials()
    base_url = jira_check_base_url(ctx.jira_base_url)

    payload = {
        "fields": {
            "project": {"key": ctx.jira_project},
            "summary": FEATURE_NAME,
            "issuetype": {"name": ctx.jira_issue_type},
            "description": jira_description(FEATURE_SPEC),
        }
    }
    auth = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
    request = urllib.request.Request(
        f"{base_url}/rest/api/3/issue",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=JIRA_TIMEOUT_SECONDS) as response:
            status_code = response.status
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = jira_error_detail(exc.read().decode("utf-8", errors="replace"))
        hints = {
            401: "check JIRA_EMAIL and JIRA_API_TOKEN",
            403: "the account lacks permission to create issues in this project",
            404: f"project '{ctx.jira_project}' or site not found, or no access to it",
        }
        hint = hints.get(exc.code, "")
        if exc.code == 400 and "issuetype" in detail.lower():
            hint = "set a valid type with --jira-issue-type (e.g. Task, Story)"
        raise PipelineError(
            f"Jira returned HTTP {exc.code}" + (f" ({hint})" if hint else "")
            + (f": {detail}" if detail else "")
        ) from None
    except urllib.error.URLError as exc:
        raise PipelineError(f"Could not reach Jira at {base_url}: {exc.reason}") from None
    except TimeoutError:
        raise PipelineError(f"Jira request timed out after {JIRA_TIMEOUT_SECONDS}s") from None

    try:
        key = json.loads(body)["key"]
    except (ValueError, KeyError, TypeError):
        raise PipelineError(f"Jira returned HTTP {status_code} without an issue key") from None
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*-\d+", str(key)):
        raise PipelineError(f"Jira returned an unexpected issue key: {key!r}")
    return key, f"{base_url}/browse/{key}"


def existing_jira_key(ctx: Context) -> Optional[tuple[str, str]]:
    """Key already recorded in problem-spec.md, so re-runs do not create duplicates."""
    match = re.search(
        rf"^{re.escape(JIRA_LINE_PREFIX)}\s*\[({re.escape(ctx.jira_project)}-\d+)\]\(([^)]+)\)",
        read_text(ctx.artifacts / ARTIFACT_FILES[1]), re.MULTILINE,
    )
    return (match.group(1), match.group(2)) if match else None


def ensure_jira_issue(ctx: Context) -> str:
    """Create the Jira issue once per feature; returns a one-line status for the gate."""
    if ctx.skip_jira:
        return "Jira skipped (--skip-jira)"
    if ctx.jira_key:
        return f"Jira {ctx.jira_key} (reused from this run)"

    existing = None if ctx.new_jira_issue else existing_jira_key(ctx)
    if existing:
        ctx.jira_key, ctx.jira_url = existing
        log(f"  [jira] reusing {ctx.jira_key} from problem-spec.md (use --new-jira-issue to force a new one)")
        return f"Jira {ctx.jira_key} (reused)"

    log(f"  [jira] creating issue in project {ctx.jira_project} on {ctx.jira_base_url} ...")
    ctx.jira_key, ctx.jira_url = jira_create_issue(ctx)
    log(f"  [jira] created {ctx.jira_key}: {ctx.jira_url}")
    return f"Jira {ctx.jira_key} created"


def inject_jira_reference(text: str, key: str, url: str) -> str:
    lines = [line for line in text.splitlines() if not line.startswith(JIRA_LINE_PREFIX)]
    reference = f"{JIRA_LINE_PREFIX} [{key}]({url})"
    for index, line in enumerate(lines):
        if line.startswith("# "):
            return "\n".join(lines[:index + 1] + ["", reference] + lines[index + 1:])
    return "\n".join([reference, ""] + lines)


# --------------------------------------------------------------------------- #
# Phases 1-4: documents
# --------------------------------------------------------------------------- #
def phase1_requirements(ctx: Context, feedback: str) -> PhaseResult:
    # Create the ticket first: if Jira fails nothing is written, so no half-done phase.
    jira_status = ensure_jira_issue(ctx)

    def template() -> str:
        f = scan_codebase(ctx)
        return f"""# Problem Specification - {FEATURE_NAME}

## 1. Problem
Users booking a meeting room cannot narrow the room list by size. They must read
every "Capacity N" label, and after a conflict the suggested alternatives are only
filtered by the attendee count typed in the form.

## 2. Goals
- G1: Rooms carry a well-defined integer capacity (default {DEFAULT_CAPACITY}).
- G2: `GET /rooms/available` can filter by an optional `min_capacity`.
- G3: Users can filter rooms by minimum capacity while booking.
- G4: Capacity is clearly visible in every calendar room header.

## 3. User stories
- As an organiser I want to see only rooms that seat at least N people, so I can
  pick a suitable room quickly.
- As an organiser I want capacity shown in the calendar header, so I can judge a
  room without opening the booking form.

## 4. Acceptance criteria
| ID | Criterion | Verification |
|----|-----------|--------------|
| AC1 | `GET /rooms/available?...&min_capacity=10` returns only rooms with capacity >= 10 | pytest |
| AC2 | Omitting `min_capacity` returns exactly the previous result set | pytest (existing tests) |
| AC3 | `min_capacity=0` or a non-integer is rejected with HTTP 422 | pytest |
| AC4 | `POST /rooms` without `capacity` creates a room with capacity {DEFAULT_CAPACITY} | pytest |
| AC5 | Booking form offers a "Minimum capacity" input that narrows the room list | manual / build |
| AC6 | Each calendar room header shows its capacity | manual |

## 5. Gap analysis (live scan of the repository)
| Requirement | Status |
|-------------|--------|
| `Room.capacity` integer column | {status(f['model_capacity'])} (column exists, non-null) |
| Model default of {DEFAULT_CAPACITY} | {status(f['model_default'])} |
| `RoomCreate.capacity` field | {status(f['schema_create_capacity'])} (required, 1..100) |
| `RoomCreate` default | {status(f['schema_default'])} |
| `RoomResponse` schema | {status(f['schema_response'])} (no response schema exists yet) |
| `min_capacity` on `/rooms/available` | {status(f['api_min_capacity'])} |
| Booking-form capacity filter | {status(f['ui_filter'])} |
| Capacity in calendar room header | {status(f['ui_header_capacity'])} (rendered as "Capacity N") |
| Clearer header wording | {status(f['ui_header_clear'])} |
| `min_capacity` pytest | {status(f['test_min_capacity'])} |

Note: `/rooms/available` already filters on `capacity >= attendees`. `min_capacity`
is an additional, independent lower bound; the effective filter is
`capacity >= max(attendees, min_capacity)`.

## 6. Out of scope
Maximum-capacity filter, room amenities, DB migrations tooling, auth.

## 7. Risks and assumptions
- Existing rows already have non-null capacity, so no data migration is needed.
- Adding a default to `RoomCreate.capacity` relaxes the `POST /rooms` contract.
- A new `response_model` must keep the existing JSON shape (`id`, `name`, `capacity`).
{feedback_section(feedback)}"""

    result = generate_document(
        ctx, 1, "Requirement Analysis Agent",
        "Write problem-spec.md: problem, goals, user stories, acceptance criteria, "
        "a gap analysis against the codebase facts, scope, and risks.",
        [], template, feedback,
    )

    if ctx.jira_key and ctx.jira_url:
        spec = ctx.artifacts / ARTIFACT_FILES[1]
        write_artifact(spec, inject_jira_reference(read_text(spec), ctx.jira_key, ctx.jira_url))
    result.summary += f"; {jira_status}"
    return result


def phase2_architecture(ctx: Context, feedback: str) -> PhaseResult:
    def template() -> str:
        return f"""# Architecture Review - {FEATURE_NAME}

## 1. Impact summary
| Layer | Component | Change | Risk |
|-------|-----------|--------|------|
| Data | `models.Room` | add Python-side default for `capacity`; no schema change | Low |
| API | `schemas.py` | `RoomCreate` default, new `RoomResponse` | Low |
| API | `GET /rooms/available` | optional `min_capacity` query parameter | Low |
| API | `GET /rooms`, `POST /rooms` | declare `response_model=RoomResponse` | Low |
| UI | `Booking.jsx` | minimum-capacity filter for room choices | Low |
| UI | `Calendar.jsx` | clearer capacity label in room header | Very low |
| Test | `test_bookings.py` | new filter and default tests | None |

## 2. Key decisions
1. **Filter server-side for `/rooms/available`.** The endpoint already owns
   availability and capacity logic; a single SQL predicate avoids shipping rooms
   the client would discard and keeps one source of truth.
2. **Filter client-side for the room dropdown.** `rooms` is already loaded in
   context, so no extra request is needed.
3. **`min_capacity` is optional and additive.** Existing callers are unaffected
   (backwards compatible). Validation `ge=1` returns 422 for nonsense input.
4. **Python-side default, not a DB migration.** The column already exists with
   NOT NULL; `default=` only affects inserts through SQLAlchemy, so
   `meeting_room.db` needs no migration.
5. **Single constant** `DEFAULT_ROOM_CAPACITY` in `models.py`, imported by schemas.

## 3. API contract
```
GET /rooms/available?start=<iso>&end=<iso>&attendees=<int>[&min_capacity=<int>]
200 -> [{{"id": int, "name": str, "capacity": int}}]
400 -> invalid timestamps / attendees
422 -> min_capacity < 1 or not an integer
```

## 4. Alternatives rejected
- New endpoint `/rooms/search`: duplicates availability logic.
- Filtering only in React: leaves the API unable to serve other clients.
- Alembic migration: unjustified overhead for a default value.

## 5. Backwards compatibility and rollout
No breaking changes. Route order is preserved (`/rooms/available` stays static).
Rollback is a revert of the touched files; no data to undo.
{feedback_section(feedback)}"""

    return generate_document(
        ctx, 2, "Architecture Agent",
        "Write architecture.md: impact table by layer, key decisions with rationale, "
        "the API contract, rejected alternatives, and compatibility/rollback notes.",
        ["problem-spec.md"], template, feedback,
    )


def phase3_design(ctx: Context, feedback: str) -> PhaseResult:
    def template() -> str:
        jsx_state = (
            'const [minCapacity, setMinCapacity] = useState("");\n'
            "const visibleRooms = rooms.filter(\n"
            "  (room) =>\n"
            "    !minCapacity ||\n"
            "    room.capacity >= Number(minCapacity) ||\n"
            "    String(room.id) === String(form.room_id)\n"
            ");"
        )
        return f"""# Low-Level Design - {FEATURE_NAME}

## 1. Backend

### models.py
```python
DEFAULT_ROOM_CAPACITY = {DEFAULT_CAPACITY}
capacity = Column(Integer, nullable=False, default=DEFAULT_ROOM_CAPACITY)
```

### schemas.py
```python
class RoomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    capacity: int = Field(default=DEFAULT_ROOM_CAPACITY, ge=1, le=100)

class RoomResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    capacity: int
```

### main.py
```python
def get_available_rooms(start: datetime, end: datetime, attendees: int,
                        min_capacity: Optional[int] = Query(None, ge=1),
                        db: Session = Depends(get_db)):
    room_query = db.query(models.Room).filter(models.Room.capacity >= attendees)
    if min_capacity is not None:
        room_query = room_query.filter(models.Room.capacity >= min_capacity)
    rooms = room_query.all()
    # ...per-room overlap check unchanged...
```
`response_model` is set to `RoomResponse` / `list[RoomResponse]` on `POST /rooms`,
`GET /rooms` and `GET /rooms/available`.

## 2. Frontend

### Booking.jsx
```jsx
{jsx_state}
```
- New labelled `<input type="number" min="1">` above the Room select.
- Room `<select>` maps over `visibleRooms`; the currently selected room is always
  kept visible so the controlled select never loses its value.
- `findAvailableRooms()` appends `&min_capacity=N` when the filter is set.

### Calendar.jsx
Room header text changes from `Capacity N` to `Capacity: N seats`.

### Wireframe
```
Minimum capacity (optional)  [ 8   ]
Room                         [ Boardroom - Capacity 12 v ]
```
```
| Room A         | Boardroom      |
| Capacity: 4 s. | Capacity: 12 s.|
```

## 3. Test design
| Test | Asserts |
|------|---------|
| `test_available_rooms_min_capacity` | small + large rooms both listed unfiltered; with `min_capacity=10` only rooms >= 10; `min_capacity=0` -> 422 |
| `test_room_default_capacity` | `POST /rooms` without capacity -> 201 and capacity == {DEFAULT_CAPACITY} |
| existing suite | unchanged behaviour with no `min_capacity` |

## 4. Edge cases
- `min_capacity` below `attendees`: attendees still governs (stricter bound wins).
- `min_capacity` larger than every room: empty list, UI shows existing "no rooms" text.
- Filter hides the selected room: selected room stays in the dropdown.
{feedback_section(feedback)}"""

    return generate_document(
        ctx, 3, "Design Agent",
        "Write design.md: low-level design for models, schemas, endpoint, React state "
        "and components, wireframes, test design, and edge cases.",
        ["problem-spec.md", "architecture.md"], template, feedback,
    )


def phase4_plan(ctx: Context, feedback: str) -> PhaseResult:
    def template() -> str:
        rows = [
            ("T1", "backend/app/models.py", "Add DEFAULT_ROOM_CAPACITY + column default", "py_compile"),
            ("T2", "backend/app/schemas.py", "RoomCreate default, RoomResponse", "py_compile"),
            ("T3", "backend/app/main.py", "min_capacity param, response models", "pytest"),
            ("T4", "frontend/src/Booking.jsx", "Min-capacity input, filtered room list, API param", "vite build"),
            ("T5", "frontend/src/Calendar.jsx", "Clearer capacity label in room header", "vite build"),
            ("T6", "backend/tests/test_bookings.py", "min_capacity + default capacity tests", "pytest"),
        ]
        table = "\n".join(
            f"| {a} | `{b}` | {c} | {d} |" for a, b, c, d in rows
        )
        return f"""# Implementation Plan - {FEATURE_NAME}

## Ordered tasks
| ID | File | Change | Verification |
|----|------|--------|--------------|
{table}

## Dependencies
T1 -> T2 -> T3 -> T6 (schemas import the constant from models; the endpoint uses
`RoomResponse`; tests exercise the endpoint). T4 and T5 are independent of the backend
and can proceed in parallel.

## Execution rules
- Patches are anchored and idempotent: each anchor must match exactly once, and
  re-running a patched file is a no-op.
- Originals are backed up under `artifacts/.backup/<run-id>/` and restored if the
  Phase 5 gate is rejected.
- Keep the diff under {DIFF_LINE_BUDGET} added lines; no new dependencies.

## Definition of done
All acceptance criteria in `problem-spec.md` verified; full pytest suite green;
frontend builds; README and AGENTIC_WORKFLOW.md updated; local smoke test passes.
{feedback_section(feedback)}"""

    return generate_document(
        ctx, 4, "Planning Agent",
        "Write plan.md: ordered tasks (file, change, verification), dependencies, "
        "execution rules, and a definition of done.",
        ["design.md"], template, feedback,
    )


# --------------------------------------------------------------------------- #
# Phase 5: deterministic, idempotent, reversible code generation
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Patch:
    key: str          # key into FILES
    desc: str
    marker: str       # single-line text that is present once the patch is applied
    old: str = ""     # anchor text (must occur exactly once); "" for append patches
    new: str = ""
    append: str = ""


NEW_TESTS = '''
# T14 - Filter available rooms by min_capacity
def test_available_rooms_min_capacity():

    small_id = client.post(
        "/rooms",
        json={"name": "T14 Small Room", "capacity": 4}
    ).json()["id"]

    large_id = client.post(
        "/rooms",
        json={"name": "T14 Large Room", "capacity": 12}
    ).json()["id"]

    params = {
        "start": "2026-09-19T10:00:00+05:30",
        "end": "2026-09-19T11:00:00+05:30",
        "attendees": 2
    }

    unfiltered = {
        room["id"]
        for room in client.get("/rooms/available", params=params).json()
    }

    assert {small_id, large_id} <= unfiltered

    response = client.get(
        "/rooms/available",
        params={**params, "min_capacity": 10}
    )

    assert response.status_code == 200

    rooms = response.json()
    room_ids = {room["id"] for room in rooms}

    assert large_id in room_ids
    assert small_id not in room_ids
    assert all(room["capacity"] >= 10 for room in rooms)

    invalid = client.get(
        "/rooms/available",
        params={**params, "min_capacity": 0}
    )

    assert invalid.status_code == 422


# T15 - Room capacity defaults when omitted
def test_room_default_capacity():

    response = client.post("/rooms", json={"name": "T15 Default Room"})

    assert response.status_code == 201
    assert response.json()["capacity"] == 10
'''

JSX_FILTER_INPUT = (
    '<label>Minimum capacity (optional)</label>\n'
    '\n'
    '          <input\n'
    '            type="number"\n'
    '            min="1"\n'
    '            value={minCapacity}\n'
    '            onChange={(event) => setMinCapacity(event.target.value)}\n'
    '            placeholder="Any"\n'
    '          />\n'
    '\n'
    '          <label>Room</label>'
)

JSX_STATE = (
    '  const [availableError, setAvailableError] = useState("");\n'
    '  const [minCapacity, setMinCapacity] = useState("");\n'
    '\n'
    '  const visibleRooms = rooms.filter(\n'
    '    (room) =>\n'
    '      !minCapacity ||\n'
    '      room.capacity >= Number(minCapacity) ||\n'
    '      String(room.id) === String(form.room_id)\n'
    '  );'
)

ROOM_RESPONSE_CLASS = (
    "class RoomResponse(BaseModel):\n"
    "\n"
    "    model_config = ConfigDict(from_attributes=True)\n"
    "\n"
    "    id: int\n"
    "\n"
    "    name: str\n"
    "\n"
    "    capacity: int\n"
    "\n"
    "\n"
    "class BookingCreate(BaseModel):"
)

PATCHES: list[Patch] = [
    # ---- models.py
    Patch("models", "DEFAULT_ROOM_CAPACITY constant",
          marker="DEFAULT_ROOM_CAPACITY = 10",
          old="from .database import Base",
          new="from .database import Base\n\nDEFAULT_ROOM_CAPACITY = 10"),
    Patch("models", "capacity column default",
          marker="default=DEFAULT_ROOM_CAPACITY",
          old="capacity = Column(Integer, nullable=False)",
          new="capacity = Column(Integer, nullable=False, default=DEFAULT_ROOM_CAPACITY)"),
    # ---- schemas.py
    Patch("schemas", "import ConfigDict",
          marker="import BaseModel, ConfigDict, Field",
          old="from pydantic import BaseModel, Field",
          new="from pydantic import BaseModel, ConfigDict, Field"),
    Patch("schemas", "import default constant",
          marker="from .models import DEFAULT_ROOM_CAPACITY",
          old="from datetime import datetime",
          new="from datetime import datetime\n\nfrom .models import DEFAULT_ROOM_CAPACITY"),
    Patch("schemas", "RoomCreate default capacity",
          marker="Field(default=DEFAULT_ROOM_CAPACITY",
          old="capacity: int = Field(ge=1, le=100)",
          new="capacity: int = Field(default=DEFAULT_ROOM_CAPACITY, ge=1, le=100)"),
    Patch("schemas", "RoomResponse schema",
          marker="class RoomResponse(BaseModel):",
          old="class BookingCreate(BaseModel):",
          new=ROOM_RESPONSE_CLASS),
    # ---- main.py
    Patch("main", "import Optional",
          marker="from typing import Optional",
          old="from zoneinfo import ZoneInfo",
          new="from zoneinfo import ZoneInfo\nfrom typing import Optional"),
    Patch("main", "import RoomResponse",
          marker="RoomCreate, RoomResponse, BookingCreate",
          old="from .schemas import RoomCreate, BookingCreate",
          new="from .schemas import RoomCreate, RoomResponse, BookingCreate"),
    Patch("main", "POST /rooms response_model",
          marker='@app.post("/rooms", status_code=201, response_model=RoomResponse)',
          old='@app.post("/rooms", status_code=201)',
          new='@app.post("/rooms", status_code=201, response_model=RoomResponse)'),
    Patch("main", "GET /rooms response_model",
          marker='@app.get("/rooms", response_model=list[RoomResponse])',
          old='@app.get("/rooms")',
          new='@app.get("/rooms", response_model=list[RoomResponse])'),
    Patch("main", "GET /rooms/available response_model",
          marker='@app.get("/rooms/available", response_model=list[RoomResponse])',
          old='@app.get("/rooms/available")',
          new='@app.get("/rooms/available", response_model=list[RoomResponse])'),
    Patch("main", "min_capacity query parameter",
          marker="min_capacity: Optional[int] = Query(None, ge=1)",
          old="def get_available_rooms(start: datetime, end: datetime, attendees: int, "
              "db: Session = Depends(get_db)):",
          new="def get_available_rooms(\n"
              "    start: datetime,\n"
              "    end: datetime,\n"
              "    attendees: int,\n"
              "    min_capacity: Optional[int] = Query(None, ge=1),\n"
              "    db: Session = Depends(get_db)\n"
              "):"),
    Patch("main", "min_capacity filter",
          marker="if min_capacity is not None:",
          old="    rooms = db.query(models.Room).filter(models.Room.capacity >= attendees).all()",
          new="    room_query = db.query(models.Room).filter(models.Room.capacity >= attendees)\n"
              "\n"
              "    if min_capacity is not None:\n"
              "        room_query = room_query.filter(models.Room.capacity >= min_capacity)\n"
              "\n"
              "    rooms = room_query.all()"),
    # ---- Booking.jsx
    Patch("booking", "minCapacity state + visibleRooms",
          marker="const visibleRooms = rooms.filter(",
          old='  const [availableError, setAvailableError] = useState("");',
          new=JSX_STATE),
    Patch("booking", "min-capacity input",
          marker="Minimum capacity (optional)",
          old="<label>Room</label>",
          new=JSX_FILTER_INPUT),
    Patch("booking", "room select uses visibleRooms",
          marker="{visibleRooms.map((room) => (",
          old="{rooms.map((room) => (",
          new="{visibleRooms.map((room) => ("),
    Patch("booking", "pass min_capacity to API",
          marker='"&min_capacity="',
          old="Number(form.attendees || 1);",
          new='Number(form.attendees || 1) +\n'
              '        (minCapacity ? "&min_capacity=" + Number(minCapacity) : "");'),
    # ---- Calendar.jsx
    Patch("calendar", "clearer capacity label in room header",
          marker="Capacity: {room.capacity} seats",
          old="Capacity {room.capacity}",
          new="Capacity: {room.capacity} seats"),
    # ---- tests
    Patch("tests", "min_capacity + default capacity tests",
          marker="def test_available_rooms_min_capacity",
          append=NEW_TESTS),
]


def backup_file(ctx: Context, path: Path) -> None:
    target = ctx.backups / path.relative_to(ctx.root)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def restore_backups(ctx: Context) -> int:
    restored = 0
    if ctx.backups.exists():
        for saved in ctx.backups.rglob("*"):
            if saved.is_file():
                destination = ctx.root / saved.relative_to(ctx.backups)
                shutil.copy2(saved, destination)
                restored += 1
    return restored


def patch_applied(ctx: Context, patch: Patch) -> bool:
    return patch.marker in read_text(ctx.path(patch.key))


def apply_patch(ctx: Context, patch: Patch) -> str:
    path = ctx.path(patch.key)
    if not path.exists():
        raise PatchError(f"{FILES[patch.key]} does not exist")

    # Work on raw bytes-as-text so the file's own line endings are preserved.
    raw = path.read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"

    def to_eol(text: str) -> str:
        return text.replace("\n", eol)

    if patch.marker in raw:
        return "skipped (already applied)"

    if patch.append:
        body = raw if raw.endswith(eol) else raw + eol
        updated = body + to_eol(patch.append)
    else:
        old = to_eol(patch.old)
        count = raw.count(old)
        if count != 1:
            raise PatchError(
                f"{FILES[patch.key]}: anchor for '{patch.desc}' matched {count} times "
                f"(expected exactly 1). The file has drifted from the expected shape; "
                f"aborting instead of guessing."
            )
        updated = raw.replace(old, to_eol(patch.new), 1)

    backup_file(ctx, path)
    path.write_bytes(updated.encode("utf-8"))
    return "applied"


def phase5_codegen(ctx: Context, feedback: str) -> PhaseResult:
    if feedback:
        log(f"  [feedback] {feedback}")
        log("  Note: code edits are deterministic; feedback is recorded in the audit log.")

    restore_backups(ctx)  # retry starts from the pristine state of this run

    applied, skipped, touched = 0, 0, set()
    try:
        for patch in PATCHES:
            outcome = apply_patch(ctx, patch)
            log(f"  - {FILES[patch.key]}: {patch.desc}: {outcome}")
            if outcome == "applied":
                applied += 1
                touched.add(ctx.path(patch.key))
            else:
                skipped += 1
    except PipelineError:
        restored = restore_backups(ctx)
        log(f"  [rollback] restored {restored} file(s) after patch failure")
        raise

    missing = [p.desc for p in PATCHES if not patch_applied(ctx, p)]
    if missing:
        raise PatchError(f"Post-check failed, markers missing for: {', '.join(missing)}")

    return PhaseResult(
        True,
        f"{applied} patch(es) applied, {skipped} already present; "
        f"{len(touched)} file(s) modified",
        sorted(touched),
    )


# --------------------------------------------------------------------------- #
# Phase 6: code review + token optimisation
# --------------------------------------------------------------------------- #
TRACKED_FOR_REVIEW = [FILES[k] for k in ("models", "schemas", "main", "tests", "booking", "calendar")]
DEBUG_PATTERNS = re.compile(r"console\.log|\bprint\(|\bTODO\b|\bFIXME\b|\bdebugger\b|breakpoint\(")


def git_available(ctx: Context) -> bool:
    code, _ = run_cmd(["git", "rev-parse", "--is-inside-work-tree"], ctx.root, 20)
    return code == 0


def phase6_review(ctx: Context, feedback: str) -> PhaseResult:
    findings: list[tuple[str, str]] = []   # (severity, message)

    # 1. Every expected patch must be present.
    missing = [p.desc for p in PATCHES if not patch_applied(ctx, p)]
    for desc in missing:
        findings.append(("ERROR", f"Expected change missing: {desc}"))

    # 2. Python files must compile.
    for key in ("models", "schemas", "main", "tests"):
        code, output = run_cmd([sys.executable, "-m", "py_compile", str(ctx.path(key))], ctx.root, 60)
        if code != 0:
            findings.append(("ERROR", f"{FILES[key]} does not compile: {output.strip()[:200]}"))

    # 3. Diff footprint and leftover debug code.
    diff_text, added, removed = "", 0, 0
    if git_available(ctx):
        _, diff_text = run_cmd(["git", "diff", "--unified=0", "--", *TRACKED_FOR_REVIEW], ctx.root, 60)
        for line in diff_text.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
                if DEBUG_PATTERNS.search(line):
                    findings.append(("WARN", f"Debug/TODO marker in added line: {line[:80].strip()}"))
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1
        if not diff_text.strip():
            findings.append(("INFO", "git diff is empty (changes may already be committed)"))
        if added > DIFF_LINE_BUDGET:
            findings.append(("WARN", f"Diff adds {added} lines (budget {DIFF_LINE_BUDGET})"))
        _, porcelain = run_cmd(["git", "status", "--porcelain"], ctx.root, 30)
        allowed_prefixes = tuple(TRACKED_FOR_REVIEW) + ("artifacts", "README.md",
                                                         "AGENTIC_WORKFLOW.md", "agent_orchestrator.py")
        for line in porcelain.splitlines():
            changed = line[3:].strip().strip('"').replace("\\", "/")
            if changed and not changed.startswith(allowed_prefixes):
                findings.append(("WARN", f"Unexpected change outside feature scope: {changed}"))
    else:
        findings.append(("WARN", "git not available: diff-based checks skipped"))

    # 4. Backend semantics spot-checks.
    main_src = read_text(ctx.path("main"))
    dynamic_route = main_src.find('"/rooms/{')
    if dynamic_route != -1 and dynamic_route < main_src.find('"/rooms/available"'):
        findings.append(("ERROR", "Static /rooms/available must be declared before /rooms/{id}"))
    if "min_capacity" in main_src and "ge=1" not in main_src:
        findings.append(("WARN", "min_capacity has no lower-bound validation"))

    # 5. Token ledger.
    total_in = sum(item["prompt_tokens"] for item in ctx.ledger)
    total_out = sum(item["output_tokens"] for item in ctx.ledger)
    largest = max(ctx.ledger, key=lambda item: item["prompt_tokens"], default=None)
    if largest and largest["prompt_tokens"] > PROMPT_TOKEN_BUDGET:
        findings.append(("WARN", f"Largest prompt ({largest['role']}) is "
                                 f"~{largest['prompt_tokens']} tokens"))
    diff_tokens = estimate_tokens(diff_text)

    errors = [m for s, m in findings if s == "ERROR"]
    ledger_rows = "\n".join(
        f"| {i['phase']} | {i['role']} | {i['mode']} | {i['prompt_tokens']} | {i['output_tokens']} |"
        for i in ctx.ledger
    ) or "| - | - | - | - | - |"
    finding_rows = "\n".join(f"- **{s}**: {m}" for s, m in findings) or "- No findings."

    llm_review = ""
    if ctx.agent_cmd and diff_text.strip():
        prompt = build_prompt(
            "Code Review Agent",
            "Review this diff for correctness, security, backwards compatibility and "
            "token/size efficiency. List concrete issues only.",
            {"git diff": diff_text[:20000]}, scan_codebase(ctx), feedback,
        )
        llm_review = "\n## Agent review\n\n" + run_agent(ctx, 6, "Code Review Agent", prompt, lambda: "")

    report = f"""# Code Review & Token Optimisation - {FEATURE_NAME}

**Verdict:** {'FAIL' if errors else 'PASS'} ({len(errors)} error(s), {len(findings) - len(errors)} other finding(s))

## Findings
{finding_rows}

## Diff footprint
- Added lines: {added}, removed lines: {removed} (budget {DIFF_LINE_BUDGET} added)
- Estimated tokens to review the full diff: ~{diff_tokens}

## Token ledger (estimates, ~4 chars/token)
| Phase | Agent | Mode | Prompt tokens | Output tokens |
|-------|-------|------|---------------|---------------|
{ledger_rows}

Totals: ~{total_in} prompt / ~{total_out} output tokens.

## Token-efficiency practices applied
- Each agent receives only the previous artifact(s), never the whole repository.
- Code generation is deterministic patching: zero LLM tokens for edits.
- Prompts above {PROMPT_TOKEN_BUDGET} tokens are flagged.
- Diff-based review: only changed lines are inspected.
{llm_review}{feedback_section(feedback)}"""
    target = ctx.artifacts / ARTIFACT_FILES[6]
    write_artifact(target, report)

    summary = f"{'FAIL' if errors else 'PASS'}: {len(errors)} error(s), " \
              f"{len(findings) - len(errors)} other finding(s); diff +{added}/-{removed}"
    return PhaseResult(not errors, summary, [target])


# --------------------------------------------------------------------------- #
# Phase 7: QA & testing
# --------------------------------------------------------------------------- #
def parse_pytest_summary(output: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for number, word in re.findall(r"(\d+) (passed|failed|errors?|skipped)", output):
        counts["error" if word.startswith("error") else word] = int(number)
    return counts


def phase7_qa(ctx: Context, feedback: str) -> PhaseResult:
    base = [sys.executable, "-m", "pytest", "tests", "-q", "--tb=short", "-p", "no:cacheprovider"]

    log("  running full pytest suite ...")
    full_code, full_out = run_cmd(base, ctx.backend, 600)
    full = parse_pytest_summary(full_out)

    log("  running new feature tests ...")
    new_code, new_out = run_cmd(base + ["-k", "min_capacity or default_capacity"], ctx.backend, 300)
    new = parse_pytest_summary(new_out)

    build_line = "skipped (--skip-frontend-build)"
    build_ok = True
    frontend = ctx.root / "frontend"
    if not ctx.skip_build:
        npm = shutil.which("npm")
        if npm and (frontend / "node_modules").exists():
            log("  building frontend (vite) ...")
            code, out = run_cmd([npm, "run", "build"], frontend, 600)
            build_ok = code == 0
            build_line = "PASS" if build_ok else f"FAIL\n```\n{out[-1500:]}\n```"
        else:
            build_line = "skipped (npm or frontend/node_modules not found)"

    ok = (full_code == 0 and full["passed"] > 0 and full["failed"] == 0 and full["error"] == 0
          and new_code == 0 and new["passed"] >= 2 and build_ok)

    report = f"""# Test Report - {FEATURE_NAME}

**Overall:** {'PASS' if ok else 'FAIL'}
**Generated:** {dt.datetime.now().isoformat(timespec='seconds')}

## Results
| Check | Result | Detail |
|-------|--------|--------|
| Full backend suite | {'PASS' if full_code == 0 else 'FAIL'} | {full['passed']} passed, {full['failed']} failed, {full['error']} errors |
| New feature tests (`min_capacity`, default capacity) | {'PASS' if new_code == 0 and new['passed'] >= 2 else 'FAIL'} | {new['passed']} passed, {new['failed']} failed |
| Frontend production build | {build_line.splitlines()[0]} | `npm run build` |

## Acceptance criteria coverage
| AC | Covered by |
|----|------------|
| AC1 filter returns rooms >= min_capacity | `test_available_rooms_min_capacity` |
| AC2 no param -> unchanged behaviour | existing suite |
| AC3 `min_capacity=0` -> 422 | `test_available_rooms_min_capacity` |
| AC4 default capacity | `test_room_default_capacity` |
| AC5 booking-form filter | frontend build only (no UI test harness) - manual check |
| AC6 calendar header capacity | frontend build only - manual check |

## Full suite output (tail)
```
{full_out[-2500:].strip()}
```
{('## Frontend build failure' + chr(10) + build_line) if not build_ok else ''}
{feedback_section(feedback)}"""
    target = ctx.artifacts / ARTIFACT_FILES[7]
    write_artifact(target, report)

    summary = (f"{'PASS' if ok else 'FAIL'}: full suite {full['passed']} passed/{full['failed']} failed, "
               f"new tests {new['passed']} passed, build: {build_line.splitlines()[0]}")
    return PhaseResult(ok, summary, [target])


# --------------------------------------------------------------------------- #
# Phase 8: deployment (local smoke test) + documentation sync
# --------------------------------------------------------------------------- #
def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def smoke_test(ctx: Context) -> tuple[bool, str]:
    if ctx.skip_smoke:
        return True, "skipped (--skip-smoke)"

    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port),
         "--log-level", "warning"],
        cwd=ctx.backend, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 25
        while time.time() < deadline:
            if proc.poll() is not None:
                return False, "uvicorn exited during startup"
            try:
                if http_get(base + "/")[0] == 200:
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.5)
        else:
            return False, "server did not become ready in 25s"

        query = ("/rooms/available?start=2030-01-07T10:00:00%2B05:30"
                 "&end=2030-01-07T11:00:00%2B05:30&attendees=1")
        status_code, body = http_get(base + query + "&min_capacity=8")
        if status_code != 200:
            return False, f"min_capacity=8 returned HTTP {status_code}"
        rooms = json.loads(body)
        if any(room["capacity"] < 8 for room in rooms):
            return False, "response contains rooms below min_capacity"

        bad_status, _ = http_get(base + query + "&min_capacity=0")
        if bad_status != 422:
            return False, f"min_capacity=0 returned HTTP {bad_status}, expected 422"

        return True, f"PASS on port {port}: {len(rooms)} room(s) with capacity >= 8; invalid value -> 422"
    except Exception as exc:  # noqa: BLE001 - report any smoke failure as data
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def workflow_section(ctx: Context, smoke_detail: str) -> str:
    qa = ctx.results.get(7)
    approvals = "\n".join(
        f"- Phase {d['phase']} ({d['name']}): {d['decision']} via {d['mode']}"
        + (f" - feedback: {d['feedback']}" if d.get("feedback") else "")
        for d in ctx.decisions
    ) or "- (no decisions recorded)"
    total_in = sum(i["prompt_tokens"] for i in ctx.ledger)
    total_out = sum(i["output_tokens"] for i in ctx.ledger)
    return f"""

---

## Run 2: {FEATURE_NAME}

Executed by `agent_orchestrator.py` (run `{ctx.run_id}`).

| Phase | Output |
|-------|--------|
| 1 Requirement Analysis | `artifacts/problem-spec.md` |
| 2 Architecture Review | `artifacts/architecture.md` |
| 3 Low-Level Design | `artifacts/design.md` |
| 4 Implementation Planning | `artifacts/plan.md` |
| 5 Code Generation | models, schemas, main, Booking.jsx, Calendar.jsx, tests |
| 6 Code Review & Token Check | `artifacts/code-review.md` |
| 7 QA & Testing | `artifacts/test-report.md` - {qa.summary if qa else 'n/a'} |
| 8 Deployment & Docs | local smoke test: {smoke_detail} |

### Human-in-the-loop log
{approvals}

### Token estimate
~{total_in} prompt / ~{total_out} output tokens across document phases; code edits used no LLM tokens.
"""


def phase8_deploy_docs(ctx: Context, feedback: str) -> PhaseResult:
    smoke_ok, smoke_detail = smoke_test(ctx)
    log(f"  smoke test: {smoke_detail}")

    readme_patch = Patch(
        "readme", "README feature bullet",
        marker="Filter available rooms by minimum capacity",
        old="- Display daily booking count summary in the calendar header (Capstone Enhancement)",
        new="- Display daily booking count summary in the calendar header (Capstone Enhancement)\n"
            "- Filter available rooms by minimum capacity (`min_capacity` query parameter on "
            "`GET /rooms/available` and a filter in the booking form); room capacity shown "
            "in calendar headers",
    )
    workflow_patch = Patch(
        "workflow", "AGENTIC_WORKFLOW run log",
        marker=f"## Run 2: {FEATURE_NAME}",
        append=workflow_section(ctx, smoke_detail),
    )

    touched = []
    for patch in (readme_patch, workflow_patch):
        outcome = apply_patch(ctx, patch)
        log(f"  - {FILES[patch.key]}: {patch.desc}: {outcome}")
        if outcome == "applied":
            touched.append(ctx.path(patch.key))

    return PhaseResult(
        smoke_ok,
        f"Docs synced ({len(touched)} file(s) updated); smoke test: {smoke_detail}",
        touched,
    )


# --------------------------------------------------------------------------- #
# HITL gate + pipeline driver
# --------------------------------------------------------------------------- #
PHASES: list[tuple[int, str, Callable[[Context, str], PhaseResult]]] = [
    (1, "Requirement Analysis", phase1_requirements),
    (2, "Architecture Review", phase2_architecture),
    (3, "Low-Level Design (LLD)", phase3_design),
    (4, "Implementation Planning", phase4_plan),
    (5, "Backend & Frontend Code Generation", phase5_codegen),
    (6, "Code Review & Token Optimization Check", phase6_review),
    (7, "QA & Testing", phase7_qa),
    (8, "Deployment & Documentation Synchronization", phase8_deploy_docs),
]


def hitl_gate(ctx: Context, number: int, name: str, result: PhaseResult) -> tuple[str, str]:
    """Returns (decision, feedback) where decision is 'approve', 'retry' or 'abort'."""
    log()
    log(f"--- HITL checkpoint after phase {number}: {name} ---")
    log(f"Result : {result.summary}")
    for path in result.files:
        log(f"Output : {path.relative_to(ctx.root)}")
    if not result.ok:
        log("WARNING: this phase reported a problem. Approving will continue anyway.")

    if ctx.auto_approve:
        if not result.ok:
            log("AUTO-APPROVE refuses to continue past a failed phase.")
            return "abort", ""
        log("AUTO-APPROVED (--auto-approve)")
        return "approve", ""

    while True:
        try:
            answer = input(f"Approve phase {number} and continue? (y/n): ").strip().lower()
        except EOFError:
            return "abort", ""
        if answer in ("y", "yes"):
            return "approve", ""
        if answer in ("n", "no"):
            try:
                feedback = input("Feedback to re-run this phase (blank = abort pipeline): ").strip()
            except EOFError:
                return "abort", ""
            return ("retry", feedback) if feedback else ("abort", "")
        log("Please answer y or n.")


def save_state(ctx: Context) -> None:
    state = {
        "run_id": ctx.run_id,
        "feature": FEATURE_NAME,
        "updated": dt.datetime.now().isoformat(timespec="seconds"),
        "decisions": ctx.decisions,
        "token_ledger": ctx.ledger,
        "jira": {"key": ctx.jira_key, "url": ctx.jira_url},
    }
    write_artifact(ctx.artifacts / ".pipeline-state.json", json.dumps(state, indent=2))


def archive_previous_artifacts(ctx: Context, start_at: int) -> None:
    existing = [
        ctx.artifacts / name for number, name in ARTIFACT_FILES.items()
        if number >= start_at and (ctx.artifacts / name).exists()
    ]
    if not existing:
        return
    destination = ctx.artifacts / "archive" / ctx.run_id
    destination.mkdir(parents=True, exist_ok=True)
    for path in existing:
        shutil.copy2(path, destination / path.name)
    log(f"Archived {len(existing)} previous artifact(s) to {destination.relative_to(ctx.root)}")


def preflight(ctx: Context) -> None:
    missing = [rel for key, rel in FILES.items() if not ctx.path(key).exists()]
    if missing:
        raise PipelineError("Missing expected project files: " + ", ".join(missing))
    if not ctx.auto_approve and not sys.stdin.isatty():
        raise PipelineError(
            "stdin is not interactive, so human approval is impossible. "
            "Run in a terminal, or pass --auto-approve to explicitly waive the gates (CI only)."
        )


def run_pipeline(ctx: Context, start_at: int) -> int:
    preflight(ctx)
    ctx.artifacts.mkdir(exist_ok=True)
    if ctx.archive:
        archive_previous_artifacts(ctx, start_at)

    log(f"Feature : {FEATURE_NAME}")
    log(f"Root    : {ctx.root}")
    log(f"Agents  : {'external command' if ctx.agent_cmd else 'local templates (offline)'}")
    log(f"Gates   : {'AUTO-APPROVE' if ctx.auto_approve else 'human y/n after every phase'}")

    for number, name, handler in PHASES:
        if number < start_at:
            continue

        feedback = ""
        for attempt in range(1, MAX_RETRIES_PER_PHASE + 1):
            banner(number, name)
            try:
                result = handler(ctx, feedback)
            except PipelineError as exc:
                result = PhaseResult(False, f"FAILED: {exc}")
                log(f"  ERROR: {exc}")

            ctx.results[number] = result
            decision, feedback = hitl_gate(ctx, number, name, result)
            ctx.decisions.append({
                "phase": number, "name": name, "attempt": attempt, "decision": decision,
                "mode": "auto" if ctx.auto_approve else "human",
                "at": dt.datetime.now().isoformat(timespec="seconds"),
                "feedback": feedback,
            })
            save_state(ctx)

            if decision == "approve":
                break
            if decision == "abort":
                if number == 5:
                    restored = restore_backups(ctx)
                    log(f"Rolled back {restored} file(s) changed in phase 5.")
                log(f"Pipeline aborted at phase {number}.")
                return 1
            if attempt == MAX_RETRIES_PER_PHASE:
                log(f"Phase {number} rejected {MAX_RETRIES_PER_PHASE} times; aborting.")
                if number == 5:
                    restore_backups(ctx)
                return 1
            log(f"Re-running phase {number} with your feedback (attempt {attempt + 1}).")

    log()
    log("=" * 72)
    log(f"Pipeline complete: {FEATURE_NAME}")
    log(f"Artifacts in {ctx.artifacts.relative_to(ctx.root)}/ ; audit log in "
        f"artifacts/.pipeline-state.json")
    log("=" * 72)
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=f"8-phase Agentic SDLC pipeline for '{FEATURE_NAME}'.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent,
                        help="project root (default: directory of this script)")
    parser.add_argument("--agent-cmd", default=os.environ.get("AGENT_CMD"),
                        help="shell command that reads a prompt on stdin and prints Markdown "
                             "(default: $AGENT_CMD, else built-in templates)")
    parser.add_argument("--start-at", type=int, choices=range(1, 9), default=1, metavar="1-8",
                        help="resume from this phase")
    parser.add_argument("--auto-approve", action="store_true",
                        help="waive human gates (CI only); still stops on a failed phase")
    parser.add_argument("--no-archive", action="store_true",
                        help="overwrite existing artifacts without archiving them")
    parser.add_argument("--skip-frontend-build", action="store_true")
    parser.add_argument("--skip-smoke", action="store_true")
    parser.add_argument("--skip-jira", action="store_true",
                        help="do not create a Jira issue in phase 1 (offline runs)")
    parser.add_argument("--new-jira-issue", action="store_true",
                        help="create a new Jira issue even if problem-spec.md already has a key")
    parser.add_argument("--jira-domain", default=os.environ.get("JIRA_DOMAIN", JIRA_DOMAIN),
                        help=f"Jira Cloud host (default: {JIRA_DOMAIN})")
    parser.add_argument("--jira-project", default=os.environ.get("JIRA_PROJECT_KEY", JIRA_PROJECT_KEY),
                        help=f"Jira project key (default: {JIRA_PROJECT_KEY})")
    parser.add_argument("--jira-issue-type", default=os.environ.get("JIRA_ISSUE_TYPE", JIRA_ISSUE_TYPE),
                        help=f"Jira issue type name (default: {JIRA_ISSUE_TYPE})")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args(sys.argv[1:] if argv is None else argv)
    load_dotenv(args.root.resolve() / ".env")
    ctx = Context(
        root=args.root.resolve(),
        agent_cmd=args.agent_cmd,
        auto_approve=args.auto_approve,
        archive=not args.no_archive,
        skip_build=args.skip_frontend_build,
        skip_smoke=args.skip_smoke,
        jira_base_url=f"https://{re.sub(r'^https?://', '', args.jira_domain).strip('/')}",
        jira_project=args.jira_project,
        jira_issue_type=args.jira_issue_type,
        skip_jira=args.skip_jira,
        new_jira_issue=args.new_jira_issue,
    )

    try:
        return run_pipeline(ctx, args.start_at)
    except PipelineError as exc:
        log(f"ERROR: {exc}")
        return 2
    except KeyboardInterrupt:
        log("\nInterrupted. Run with --start-at N to resume.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
