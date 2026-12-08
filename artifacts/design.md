# Low-Level Design - Room Capacity Filter & Display

## 1. Backend

### models.py
```python
DEFAULT_ROOM_CAPACITY = 10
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
const [minCapacity, setMinCapacity] = useState("");
const visibleRooms = rooms.filter(
  (room) =>
    !minCapacity ||
    room.capacity >= Number(minCapacity) ||
    String(room.id) === String(form.room_id)
);
```
- New labelled `<input type="number" min="1">` above the Room select.
- Room `<select>` maps over `visibleRooms`; the currently selected room is always
  kept visible so the controlled select never loses its value.
- `findAvailableRooms()` appends `&min_capacity=N` when the filter is set.

### Calendar.jsx
Room header text changes from `Capacity N` to `Capacity: N seats`. The page header
also keeps the daily count from the earlier feature, so both are active together:
`{bookings.length} booking(s) on {formatDate(selectedDate)}`, under the timezone note.

### Wireframes
Calendar page header and grid:
```
Meeting Room Booker              < Prev  Thu, 3 Dec 2026  [date]  Next >  [+ New booking]
Times shown in India timezone
2 booking(s) on Thu, 3 Dec 2026

| Time  | Room A           | Boardroom         |
|       | Capacity: 4 seats| Capacity: 12 seats|
| 09:00 | ...              | ...               |
```
Booking form (filter sits above the room select):
```
Minimum capacity (optional)  [ 8   ]        <- number input, min 1, placeholder "Any"
Room                         [ Boardroom - Capacity 12 v ]
Title ...
```

### Component spec (as built, `Booking.jsx`)
| Item | Spec |
|------|------|
| State | `minCapacity` string, initial `""` (empty means no filter) |
| Derived | `visibleRooms` = rooms with capacity >= `minCapacity`, plus the currently selected room |
| Input | `type="number"`, `min="1"`, controlled by `minCapacity`; not part of `form`, so it never reaches the booking POST |
| Select | options come from `visibleRooms`; option text unchanged (`Name - Capacity N`) |
| API call | `findAvailableRooms()` appends `&min_capacity=<n>` only when `minCapacity` is set |
| Reset behaviour | changing the filter does not clear conflict or alternative-room panels |

## 3. Test design
| Test | Asserts |
|------|---------|
| `test_available_rooms_min_capacity` | small + large rooms both listed unfiltered; with `min_capacity=10` only rooms >= 10; `min_capacity=0` -> 422 |
| `test_room_default_capacity` | `POST /rooms` without capacity -> 201 and capacity == 10 |
| existing suite | unchanged behaviour with no `min_capacity` |

## 4. Edge cases
- `min_capacity` below `attendees`: attendees still governs (stricter bound wins).
- `min_capacity` larger than every room: empty list, UI shows existing "no rooms" text.
- Filter hides the selected room: selected room stays in the dropdown.
- Filter hides every room: a red hint ("No rooms have a capacity of N or more.") appears
  under the Room select (T9, implemented). The dropdown itself still shows only "Select room".
- Not covered by automated tests: the UI behaviours above (no frontend test harness);
  verified by `vite build` and manual check only.
