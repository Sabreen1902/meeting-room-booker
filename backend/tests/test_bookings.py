import sys
import os

sys.path.append(
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db


TEST_DATABASE_URL = "sqlite://"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)

TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False
)

Base.metadata.create_all(bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


# T1 - Valid booking
def test_valid_booking():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T1 Room",
            "capacity": 4
        }
    )

    room_id = room_response.json()["id"]

    response = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Team Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-05T10:00:00+05:30",
            "end": "2026-09-05T11:00:00+05:30"
        }
    )

    assert response.status_code == 201


# T2 - Overlapping booking
def test_overlapping_booking():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T2 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]

    first_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "First Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-06T10:00:00+05:30",
            "end": "2026-09-06T11:00:00+05:30"
        }
    )

    assert first_booking.status_code == 201

    second_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Second Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-06T10:30:00+05:30",
            "end": "2026-09-06T11:30:00+05:30"
        }
    )

    assert second_booking.status_code == 409

    data = second_booking.json()

    assert "conflict" in data["detail"]


# T3 - Back-to-back bookings
def test_back_to_back_booking():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T3 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]

    first_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "First Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-07T10:00:00+05:30",
            "end": "2026-09-07T11:00:00+05:30"
        }
    )

    second_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Second Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-07T11:00:00+05:30",
            "end": "2026-09-07T12:00:00+05:30"
        }
    )

    assert first_booking.status_code == 201
    assert second_booking.status_code == 201


# T4 - One minute overlap
def test_one_minute_overlap():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T4 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]

    first_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "First Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-08T10:00:00+05:30",
            "end": "2026-09-08T11:00:00+05:30"
        }
    )

    assert first_booking.status_code == 201

    second_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "One Minute Overlap",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-08T10:59:00+05:30",
            "end": "2026-09-08T11:59:00+05:30"
        }
    )

    assert second_booking.status_code == 409


# T5 - Outside office hours
def test_outside_office_hours():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T5 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]

    response = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Early Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-09T08:00:00+05:30",
            "end": "2026-09-09T09:00:00+05:30"
        }
    )

    assert response.status_code == 400


# T6 - Duration validation
def test_duration_validation():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T6 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]
    short_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Short Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-10T10:00:00+05:30",
            "end": "2026-09-10T10:10:00+05:30"
        }
    )

    assert short_booking.status_code == 400

    long_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Long Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-10T10:00:00+05:30",
            "end": "2026-09-10T15:00:00+05:30"
        }
    )

    assert long_booking.status_code == 400


# T7 - Attendees exceed capacity
def test_attendees_exceed_capacity():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T7 Room",
            "capacity": 4
        }
    )

    room_id = room_response.json()["id"]

    response = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Large Meeting",
            "booked_by": "Deeksha",
            "attendees": 5,
            "start": "2026-09-11T10:00:00+05:30",
            "end": "2026-09-11T11:00:00+05:30"
        }
    )

    assert response.status_code == 400


# T8 - Timestamp without offset
def test_timestamp_without_offset():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T8 Room",
            "capacity": 5
        }
    )

    room_id = room_response.json()["id"]

    response = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "No Timezone Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-12T10:00:00",
            "end": "2026-09-12T11:00:00"
        }
    )

    assert response.status_code == 400


# T9 - Same time, different rooms
def test_same_time_different_rooms():

    room1_response = client.post(
        "/rooms",
        json={
            "name": "T9 Room A",
            "capacity": 5
        }
    )

    room2_response = client.post(
        "/rooms",
        json={
            "name": "T9 Room B",
            "capacity": 5
        }
    )

    room1_id = room1_response.json()["id"]
    room2_id = room2_response.json()["id"]

    first_booking = client.post(
        "/bookings",
        json={
            "room_id": room1_id,
            "title": "Room A Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-13T10:00:00+05:30",
            "end": "2026-09-13T11:00:00+05:30"
        }
    )

    second_booking = client.post(
        "/bookings",
        json={
            "room_id": room2_id,
            "title": "Room B Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-13T10:00:00+05:30",
            "end": "2026-09-13T11:00:00+05:30"
        }
    )

    assert first_booking.status_code == 201
    assert second_booking.status_code == 201


# T10 - Available rooms
def test_available_rooms():

    booked_room_response = client.post(
        "/rooms",
        json={
            "name": "T10 Booked Room",
            "capacity": 10
        }
    )

    small_room_response = client.post(
        "/rooms",
        json={
            "name": "T10 Small Room",
            "capacity": 2
        }
    )

    available_room_response = client.post(
        "/rooms",
        json={
            "name": "T10 Available Room",
            "capacity": 10
        }
    )

    booked_room_id = booked_room_response.json()["id"]
    available_room_id = available_room_response.json()["id"]

    booking = client.post(
        "/bookings",
        json={
            "room_id": booked_room_id,
            "title": "Existing Meeting",
            "booked_by": "Deeksha",
            "attendees": 5,
            "start": "2026-09-14T10:00:00+05:30",
            "end": "2026-09-14T11:00:00+05:30"
        }
    )

    assert booking.status_code == 201

    response = client.get(
        "/rooms/available",
        params={
            "start": "2026-09-14T10:00:00+05:30",
            "end": "2026-09-14T11:00:00+05:30",
            "attendees": 5
        }
    )

    assert response.status_code == 200

    rooms = response.json()

    room_ids = []

    for room in rooms:
        room_ids.append(room["id"])

    assert booked_room_id not in room_ids

    assert small_room_response.json()["id"] not in room_ids

    assert available_room_id in room_ids

    # T11 - Get bookings by date
def test_get_bookings_by_date():

    room_response = client.post(
        "/rooms",
        json={
            "name": "T11 Room",
            "capacity": 5
        }
    )

    assert room_response.status_code == 201

    room_id = room_response.json()["id"]

    first_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Later Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-15T14:00:00+05:30",
            "end": "2026-09-15T15:00:00+05:30"
        }
    )

    assert first_booking.status_code == 201

    second_booking = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "title": "Earlier Meeting",
            "booked_by": "Deeksha",
            "attendees": 2,
            "start": "2026-09-15T10:00:00+05:30",
            "end": "2026-09-15T11:00:00+05:30"
        }
    )

    assert second_booking.status_code == 201

    response = client.get(
        "/bookings",
        params={
            "date": "2026-09-15"
        }
    )

    assert response.status_code == 200

    bookings = response.json()

    assert len(bookings) == 2

    assert bookings[0]["title"] == "Earlier Meeting"
    assert bookings[1]["title"] == "Later Meeting"


# T12 - Available rooms without timezone
def test_available_rooms_without_timezone():

    response = client.get(
        "/rooms/available",
        params={
            "start": "2026-09-16T10:00:00",
            "end": "2026-09-16T11:00:00",
            "attendees": 2
        }
    )

    assert response.status_code == 400