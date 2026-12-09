# Agentic SDLC Pipeline Implementation

This project uses an **Agentic Software Development Life Cycle (SDLC)** pipeline for a brownfield meeting room booking system: structured multi-agent handoffs, artifact-based memory, and Human-in-the-Loop (HITL) approval after every phase.

## The 8-Step Workflow

1. **Requirement Analysis:** analyse the requirement and write `artifacts/problem-spec.md`.
2. **Architecture Review:** assess FastAPI/React impact in `artifacts/architecture.md`.
3. **Low-Level Design:** wireframes and component specs in `artifacts/design.md`.
4. **Implementation Planning:** atomic tasks in `artifacts/plan.md`.
5. **Code Generation:** backend (FastAPI/SQLAlchemy) and frontend (React) changes.
6. **Code Review:** diff inspection for token efficiency and best practices in `artifacts/code-review.md`.
7. **QA & Testing:** `pytest` and frontend build, logged in `artifacts/test-report.md`.
8. **Deployment & Documentation:** local smoke test and `README.md` / `AGENTIC_WORKFLOW.md` sync.

## Tooling

- **Custom Copilot agent:** `.github/agents/sdlc-orchestrator.agent.md` runs the protocol interactively and asks for approval (y/n) before each phase.
- **Script:** `agent_orchestrator.py` runs the same 8 phases from the command line with y/n gates (`python agent_orchestrator.py`; `--start-at N` to resume; `--agent-cmd` to plug in an LLM).
- **Jira (Phase 1):** the script creates a Jira issue (site `sabreenn192.atlassian.net`, project `KAN`, type `Task`) and writes the key into `artifacts/problem-spec.md`. Credentials are read from the `JIRA_EMAIL` and `JIRA_API_TOKEN` environment variables or from the git-ignored `.env` file in the project root (copy `.env.example`; real environment variables take precedence). An existing key in `problem-spec.md` is reused, so re-runs do not create duplicates; use `--new-jira-issue` to force a new one or `--skip-jira` to run offline.

## Run 1: Daily Booking Count Summary

Calendar header shows `{bookings.length} booking(s) on <date>`. Implemented in `Calendar.jsx` with a pytest covering `GET /bookings?date=...` counts (`test_daily_booking_count`). Result at the time: 13/13 tests passed.

## Run 2: Room Capacity Filter & Display

Run on 2026-12-08 through the SDLC Orchestrator agent, with approval at every gate.

| Phase | Outcome |
|-------|---------|
| 1 Requirement Analysis | `artifacts/problem-spec.md`; gap analysis refreshed against the working tree. GitHub issue #2 could not be read (404), so requirements came from the chat description. |
| 2 Architecture Review | `artifacts/architecture.md`; all six design decisions matched the as-built diff. |
| 3 Low-Level Design | `artifacts/design.md`; wireframes and `Booking.jsx` component spec. |
| 4 Implementation Planning | `artifacts/plan.md`; T1-T6 already done, T7-T9 added (T9 approved at the gate). |
| 5 Code Generation | Empty-filter hint in `Booking.jsx` (T9); README notes (T8). Core changes (models, schemas, `min_capacity`, UI filter, header label, tests) were applied earlier by `agent_orchestrator.py`. |
| 6 Code Review | `artifacts/code-review.md`; PASS. Fixed F1 (`artifacts/.backup/` added to `.gitignore`) and F2 (send `min_capacity` only when an integer >= 1). |
| 7 QA & Testing | `artifacts/test-report.md`; **15/15** backend tests pass, frontend build OK. |
| 8 Deployment & Docs | Local uvicorn smoke test passed; README and this file synchronized. |

### What changed
- `Room.capacity` defaults to 10 (`DEFAULT_ROOM_CAPACITY`); `RoomCreate.capacity` is optional; new `RoomResponse` schema.
- `GET /rooms/available` accepts optional `min_capacity` (integer >= 1, otherwise 422).
- Booking form: "Minimum capacity" filter narrows the room list and shows a hint when no room qualifies.
- Calendar: room headers read "Capacity: N seats"; the daily booking count from Run 1 stays active.

### Verification and limits
- Local smoke test (uvicorn on the real database): `min_capacity=8` returned 4 of 5 rooms, all with capacity >= 8; `min_capacity=0` returned HTTP 422.
- UI behaviour (filter, hint, headers) is covered by the build and source review only. There is no frontend test harness, so a manual browser check is still recommended.
- Changes are uncommitted at the time of writing.

## Artifact Memory Structure
```text
artifacts/
├── problem-spec.md
├── architecture.md
├── design.md
├── plan.md
├── code-review.md
├── test-report.md
└── archive/        # previous versions of overwritten artifacts
```
