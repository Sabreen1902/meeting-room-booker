# Code Review & Token Optimisation - Room Capacity Filter & Display

Reviewed: 2026-12-08, working tree vs `HEAD` (uncommitted). Previous version archived in
`artifacts/archive/20261208-122340-agent/`.

**Verdict:** PASS with 1 housekeeping item and 3 low-severity notes. No blocking defects.

## Scope reviewed
| File | +/- | Purpose |
|------|-----|---------|
| `backend/app/models.py` | 3/1 | `DEFAULT_ROOM_CAPACITY`, column default |
| `backend/app/schemas.py` | 15/2 | `RoomCreate` default, `RoomResponse` |
| `backend/app/main.py` | 18/6 | `min_capacity` filter, `response_model`s |
| `backend/tests/test_bookings.py` | 56/0 | `min_capacity` and default-capacity tests |
| `frontend/src/Booking.jsx` | 29/2 | min-capacity input, `visibleRooms`, API param, empty hint |
| `frontend/src/Calendar.jsx` | 4/1 | "Capacity: N seats" label, daily booking count |
| `README.md` | 3/0 | feature bullet, two Booking Rules bullets |

Total: +128 / -12 lines, about 1,700 tokens for the whole diff.

## Correctness
- `min_capacity` is applied as an additional AND filter on the same query; `attendees` still
  applies, so the stricter bound wins. The overlap check per room is unchanged.
- `Query(None, ge=1)` verified by direct requests: `0`, `-3`, `2.5`, `abc` and an empty value all
  return 422; omitting the parameter keeps the old behaviour.
- `response_model=RoomResponse` keeps the JSON shape (`id`, `name`, `capacity`); existing tests
  that read `["id"]` still pass.
- `DEFAULT_ROOM_CAPACITY` lives in `models.py` and is imported by `schemas.py`; no import cycle.
- `/rooms/available` remains a static route and no `/rooms/{id}` route exists, so there is no
  path-capture conflict.
- Frontend: `visibleRooms` always keeps the selected room, so the controlled `<select>` does not
  lose its value. `minCapacity` is outside `form`, so it is never sent to `POST /bookings`.
- Both features coexist in `Calendar.jsx`: the `{bookings.length} booking(s)` line and the
  "Capacity: N seats" room headers.

## Findings
| # | Severity | Item | Recommendation |
|---|----------|------|----------------|
| F1 | Housekeeping | `artifacts/.backup/` (about 50 KB) holds full copies of source files from the earlier run and is not in `.gitignore`; it would be committed with `artifacts/`. | **Resolved at the Phase 6 gate:** `artifacts/.backup/` added to `.gitignore`. |
| F2 | Low | The filter input is client-validated only (`min="1"`). `findAvailableRooms()` only runs from the form's submit handler, so the browser's native validation blocks `0`, negatives and decimals first. If it is ever called from a plain button, the API's 422 would show the generic "Could not find available rooms". | **Resolved at the Phase 6 gate:** `min_capacity` is now sent only when it is an integer >= 1. |
| F3 | Low | The new empty-filter hint (T9) and the filter have no automated tests; there is no frontend test harness. Verified by `vite build` only. | Manual browser check before release. |
| F4 | Low | `min_capacity` has no upper bound; a very large value just returns `[]`. | Acceptable; no change. |

No leftover `console.log`, `print(`, `TODO` or `FIXME` in added lines. No new dependencies.
Line endings are preserved (no lone LF in the edited JSX files).

## Token-efficiency check
- Diff footprint is small (about 1,700 tokens), well inside the 150-added-line budget.
- Duplication: none. The constant is defined once; the filter reuses the existing query.
- Frontend adds one state variable and one derived list; no extra network requests.
- Pipeline context: each phase only read its own inputs and the specific code regions it
  needed, not the whole repository.
- Possible trim (not applied): the `RoomResponse` class uses blank lines between fields to match
  the file's existing style. Compacting would save a few lines but break consistency.
