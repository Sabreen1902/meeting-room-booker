# Problem Specification - Room Capacity Filter & Display

**Jira ticket:** [KAN-1](https://sabreenn192.atlassian.net/browse/KAN-1)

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

## 5. Gap analysis (live scan of the repository)
| Requirement | Status |
|-------------|--------|
| `Room.capacity` integer column | Done (column exists, non-null) |
| Model default of 10 | Done |
| `RoomCreate.capacity` field | Done (required, 1..100) |
| `RoomCreate` default | Done |
| `RoomResponse` schema | Done (no response schema exists yet) |
| `min_capacity` on `/rooms/available` | Done |
| Booking-form capacity filter | Done |
| Capacity in calendar room header | Done (rendered as "Capacity N") |
| Clearer header wording | Done |
| `min_capacity` pytest | Done |

Note: `/rooms/available` already filters on `capacity >= attendees`. `min_capacity`
is an additional, independent lower bound; the effective filter is
`capacity >= max(attendees, min_capacity)`.

## 6. Out of scope
Maximum-capacity filter, room amenities, DB migrations tooling, auth.

## 7. Risks and assumptions
- Existing rows already have non-null capacity, so no data migration is needed.
- Adding a default to `RoomCreate.capacity` relaxes the `POST /rooms` contract.
- A new `response_model` must keep the existing JSON shape (`id`, `name`, `capacity`).
