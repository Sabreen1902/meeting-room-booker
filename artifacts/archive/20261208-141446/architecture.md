# Architecture Review - Room Capacity Filter & Display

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
200 -> [{"id": int, "name": str, "capacity": int}]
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

## 6. As-built verification (2026-12-08)
Checked against `git diff` of the working tree:

| Decision | As built | Verdict |
|----------|----------|---------|
| Server-side `min_capacity` filter | extra `.filter(capacity >= min_capacity)` on the existing query, only when the parameter is set | Matches |
| Optional + validated | `Optional[int] = Query(None, ge=1)`, so 0 or non-integers give 422 | Matches |
| Python-side default, no migration | `default=DEFAULT_ROOM_CAPACITY` on the column; `meeting_room.db` untouched | Matches |
| Single constant | defined in `models.py`, imported by `schemas.py` (no import cycle) | Matches |
| `response_model` on room routes | applied to `POST /rooms`, `GET /rooms`, `GET /rooms/available`; shape stays `id`, `name`, `capacity` | Matches |
| Route order | `/rooms/available` is a static path and no `/rooms/{id}` route exists | Matches |

Observations (none blocking):
- The `RoomCreate` default relaxes the `POST /rooms` contract: clients may now omit `capacity`. This is additive but should be mentioned in the README.
- `response_model` filtering means any future extra `Room` column will not be exposed until `RoomResponse` is updated. This is intended.
- `min_capacity` has no upper bound; a value above every room's capacity returns an empty list, which the UI already handles.
- The frontend filter is client-side and only narrows the Room dropdown. The server-side `min_capacity` is used when fetching alternative rooms after a conflict.
- Pre-existing, out of scope: `/rooms/available` does not validate office hours or past dates the way `POST /bookings` does.
