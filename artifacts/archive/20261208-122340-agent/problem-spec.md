# Problem Specification - Room Capacity Filter & Display

## 1. Problem
Users booking a meeting room cannot narrow the room list by size. They must read
every "Capacity N" label, and after a conflict the suggested alternatives are only
filtered by the attendee count typed in the form.

## 2. Goals
- G1: Rooms carry a well-defined integer capacity (default 10).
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
| AC4 | `POST /rooms` without `capacity` creates a room with capacity 10 | pytest |
| AC5 | Booking form offers a "Minimum capacity" input that narrows the room list | manual / build |
| AC6 | Each calendar room header shows its capacity | manual |

## 5. Gap analysis (refreshed 2026-12-08 against the working tree)
The first version of this spec (2026-12-03) predicted most items as "To do". An earlier
orchestrator run has since applied the code changes to the working tree (uncommitted).

| Requirement | Status | Evidence |
|-------------|--------|----------|
| `Room.capacity` integer column | Done | `models.py` (pre-existing, non-null) |
| Model default of 10 | Done | `default=DEFAULT_ROOM_CAPACITY` |
| `RoomCreate.capacity` default | Done | `Field(default=DEFAULT_ROOM_CAPACITY, ge=1, le=100)` |
| `RoomResponse` schema | Done | `schemas.py`, used as `response_model` |
| `min_capacity` on `/rooms/available` | Done | `Query(None, ge=1)` + extra filter in `main.py` |
| Booking-form capacity filter | Done | `minCapacity` state / `visibleRooms` in `Booking.jsx` |
| Capacity in calendar room header | Done | "Capacity: N seats" in `Calendar.jsx` |
| Daily booking count kept | Done | `{bookings.length} booking(s)` in `Calendar.jsx` header |
| `min_capacity` + default-capacity pytest | Done | 15/15 pass (13 existing + 2 new) |
| Changes committed | **To do** | all changes are uncommitted |

Remaining work for this run is therefore verification, review and documentation, not new code.

## 5a. Source requirement
GitHub issue #2 could not be read (API returned 404 for Sabreen1902/meeting-room-booker#2),
and `AGENTIC_WORKFLOW.md` / commit `dacb0f9` associate #2 with the daily booking count
feature. Requirements here come from the feature description supplied in chat.

Note: `/rooms/available` already filters on `capacity >= attendees`. `min_capacity`
is an additional, independent lower bound; the effective filter is
`capacity >= max(attendees, min_capacity)`.

## 6. Out of scope
Maximum-capacity filter, room amenities, DB migrations tooling, auth.

## 7. Risks and assumptions
- Existing rows already have non-null capacity, so no data migration is needed.
- Adding a default to `RoomCreate.capacity` relaxes the `POST /rooms` contract.
- A new `response_model` must keep the existing JSON shape (`id`, `name`, `capacity`).
