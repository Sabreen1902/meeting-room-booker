# Implementation Plan - Room Capacity Filter & Display

## Ordered tasks
| ID | File | Change | Verification |
|----|------|--------|--------------|
| T1 | `backend/app/models.py` | Add DEFAULT_ROOM_CAPACITY + column default | py_compile |
| T2 | `backend/app/schemas.py` | RoomCreate default, RoomResponse | py_compile |
| T3 | `backend/app/main.py` | min_capacity param, response models | pytest |
| T4 | `frontend/src/Booking.jsx` | Min-capacity input, filtered room list, API param | vite build |
| T5 | `frontend/src/Calendar.jsx` | Clearer capacity label in room header | vite build |
| T6 | `backend/tests/test_bookings.py` | min_capacity + default capacity tests | pytest |

## Dependencies
T1 -> T2 -> T3 -> T6 (schemas import the constant from models; the endpoint uses
`RoomResponse`; tests exercise the endpoint). T4 and T5 are independent of the backend
and can proceed in parallel.

## Execution rules
- Patches are anchored and idempotent: each anchor must match exactly once, and
  re-running a patched file is a no-op.
- Originals are backed up under `artifacts/.backup/<run-id>/` and restored if the
  Phase 5 gate is rejected.
- Keep the diff under 150 added lines; no new dependencies.

## Definition of done
All acceptance criteria in `problem-spec.md` verified; full pytest suite green;
frontend builds; README and AGENTIC_WORKFLOW.md updated; local smoke test passes.
