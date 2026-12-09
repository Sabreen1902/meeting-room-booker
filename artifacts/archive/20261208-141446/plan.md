# Implementation Plan - Room Capacity Filter & Display

## Ordered tasks
Status as of 2026-12-08: T1-T6 were applied by the earlier orchestrator run and are present in the
working tree (uncommitted). Remaining tasks are reconciliation and documentation.

| ID | File | Change | Verification | Status |
|----|------|--------|--------------|--------|
| T1 | `backend/app/models.py` | Add DEFAULT_ROOM_CAPACITY + column default | py_compile | Done |
| T2 | `backend/app/schemas.py` | RoomCreate default, RoomResponse | py_compile | Done |
| T3 | `backend/app/main.py` | min_capacity param, response models | pytest | Done |
| T4 | `frontend/src/Booking.jsx` | Min-capacity input, filtered room list, API param | vite build | Done |
| T5 | `frontend/src/Calendar.jsx` | Clearer capacity label; keep daily booking count | vite build | Done |
| T6 | `backend/tests/test_bookings.py` | min_capacity + default capacity tests | pytest | Done |
| T7 | working tree | Phase 5 reconciliation: confirm T1-T6 exactly match design.md; no new code unless a mismatch is found | `git diff`, grep | To do |
| T8 | `README.md` | Note that `POST /rooms` may omit `capacity` (default 10) and document `min_capacity` | read-back | To do |
| T9 | `frontend/src/Booking.jsx` | Hint when no room meets the minimum capacity (approved at Phase 4 gate) | vite build | Done |

## Dependencies
T1 -> T2 -> T3 -> T6 (schemas import the constant from models; the endpoint uses
`RoomResponse`; tests exercise the endpoint). T4 and T5 are independent of the backend.
T7 precedes T8 (document only what is verified). Phases 6-8 follow: review, full test run, docs sync.

## Execution rules
- Patches are anchored and idempotent: each anchor must match exactly once, and
  re-running a patched file is a no-op.
- Originals are backed up under `artifacts/.backup/<run-id>/` and restored if the
  Phase 5 gate is rejected.
- Keep the diff under 150 added lines; no new dependencies.

## Definition of done
All acceptance criteria in `problem-spec.md` verified; full pytest suite green;
frontend builds; README and AGENTIC_WORKFLOW.md updated; local smoke test passes.
