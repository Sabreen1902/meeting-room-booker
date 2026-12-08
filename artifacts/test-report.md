# Test Report - Room Capacity Filter & Display

**Overall: PASS** - 15/15 backend tests, frontend build OK.
Run: 2026-12-08, after the Phase 6 fixes (F1 `.gitignore`, F2 `min_capacity` guard). Previous report
archived in `artifacts/archive/20261208-122340-agent/`.

## Results
| Check | Command (from) | Result |
|-------|----------------|--------|
| Full backend suite | `python -m pytest -q` (`backend/`) | **15 passed**, 0 failed, 0 errors |
| Feature tests | `-k "min_capacity or default_capacity or booking_count or by_date"` | 4 passed |
| Frontend production build | `npx vite build` (`frontend/`) | PASS, 30 modules, built in about 0.2 s |
| Line endings | scan of edited JSX | no lone LF (CRLF preserved) |

15 = the original 12 tests + `test_daily_booking_count` (booking-count feature) + 2 new tests for this feature.

## Acceptance criteria coverage
| AC | Criterion | Evidence | Status |
|----|-----------|----------|--------|
| AC1 | `min_capacity=10` returns only rooms >= 10 | `test_available_rooms_min_capacity` | Verified |
| AC2 | Omitting `min_capacity` leaves behaviour unchanged | existing available-rooms tests still pass | Verified |
| AC3 | `min_capacity=0` / non-integer gives 422 | test asserts 422 for `0`; `-3`, `2.5`, `abc`, empty probed manually in Phase 6 | Verified |
| AC4 | `POST /rooms` without capacity gives 10 | `test_room_default_capacity` | Verified |
| AC5 | Booking form minimum-capacity filter and empty hint | build only; no frontend test harness | **Not verified in a browser** |
| AC6 | Capacity in calendar room header; booking count still shown | build and source inspection only | **Not verified in a browser** |

## Notes and limits
- Tests freeze "today" to 2026-09-01 (autouse fixture in `test_bookings.py`) because they use fixed
  September 2026 dates and the app rejects past bookings.
- Tests use an in-memory SQLite database, so `backend/meeting_room.db` is not touched.
- The UI items (AC5, AC6) need a manual check: open the booking form, type a minimum capacity,
  confirm the room list narrows and the red hint appears when nothing matches; open the calendar
  and confirm "Capacity: N seats" and "N booking(s) on ..." are both visible.
- The README's test-count text is stale (says 12 / 13) and is corrected in Phase 8.
