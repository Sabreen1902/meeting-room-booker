from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime, date, timezone, time, timedelta
from zoneinfo import ZoneInfo
from typing import Optional
from .database import engine, Base, get_db
from . import models
from .schemas import RoomCreate, RoomResponse, BookingCreate, BookingUpdate

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)

@app.get("/")
def home():
    return {"message": "Meeting Room Booker API is running"}

@app.post("/rooms", status_code=201, response_model=RoomResponse)
def create_room(room: RoomCreate, db: Session = Depends(get_db)):
    existing_room = db.query(models.Room).filter(models.Room.name.ilike(room.name)).first()

    if existing_room:
        raise HTTPException(status_code=409, detail="Room name already exists")

    new_room = models.Room(name=room.name, capacity=room.capacity)
    db.add(new_room)
    db.commit()
    db.refresh(new_room)

    return new_room

@app.get("/rooms", response_model=list[RoomResponse])
def get_rooms(db: Session = Depends(get_db)):
    rooms = db.query(models.Room).all()
    return rooms

def validate_booking_window(room, start, end, attendees):
    if (
        start.tzinfo is None
        or start.utcoffset() is None
        or end.tzinfo is None
        or end.utcoffset() is None
    ):
        raise HTTPException(status_code=400, detail="Timestamp must include timezone offset")

    if start >= end:
        raise HTTPException(status_code=400, detail="Start time must be before end time")

    INDIA_TZ = ZoneInfo("Asia/Kolkata")

    start_local = start.astimezone(INDIA_TZ)
    end_local = end.astimezone(INDIA_TZ)

    if start_local.date() != end_local.date():
        raise HTTPException(status_code=400, detail="Booking must be on the same day")

    if start_local.time() < time(9, 0) or end_local.time() > time(18, 0):
        raise HTTPException(status_code=400, detail="Booking must be within office hours (09:00-18:00)")

    duration = end - start

    if duration < timedelta(minutes=15):
        raise HTTPException(status_code=400, detail="Booking duration must be at least 15 minutes")

    if duration > timedelta(hours=4):
        raise HTTPException(status_code=400, detail="Booking duration cannot exceed 4 hours")

    if attendees < 1:
        raise HTTPException(status_code=400, detail="There must be at least 1 attendee")

    if attendees > room.capacity:
        raise HTTPException(status_code=400, detail="Number of attendees exceeds room capacity")

    start_utc = start.astimezone(timezone.utc)
    end_utc = end.astimezone(timezone.utc)

    today_local = datetime.now(INDIA_TZ).date()

    if start_local.date() < today_local:
        raise HTTPException(status_code=400, detail="Booking date cannot be in the past")

    return start_utc, end_utc, start_local


def find_conflicting_booking(db, room_id, start_utc, end_utc, exclude_booking_id=None):
    query = db.query(models.Booking).filter(
        models.Booking.room_id == room_id,
        models.Booking.start_utc < end_utc,
        models.Booking.end_utc > start_utc
    )

    if exclude_booking_id is not None:
        query = query.filter(models.Booking.id != exclude_booking_id)

    return query.first()


@app.post("/bookings", status_code=201)
def create_booking(booking: BookingCreate, db: Session = Depends(get_db)):
    room = db.query(models.Room).filter(models.Room.id == booking.room_id).first()

    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    start_utc, end_utc, start_local = validate_booking_window(room, booking.start, booking.end, booking.attendees)

    existing_booking = find_conflicting_booking(db, booking.room_id, start_utc, end_utc, exclude_booking_id=None)

    if existing_booking:
        INDIA_TZ = ZoneInfo("Asia/Kolkata")

        existing_start_local = (
            existing_booking.start_utc
            .replace(tzinfo=timezone.utc)
            .astimezone(INDIA_TZ)
        )

        existing_end_local = (
            existing_booking.end_utc
            .replace(tzinfo=timezone.utc)
            .astimezone(INDIA_TZ)
        )

        raise HTTPException(
            status_code=409,
            detail={
                "message": "Room is already booked for this slot",
                "conflict": {
                    "id": existing_booking.id,
                    "title": existing_booking.title,
                    "start": existing_start_local.isoformat(),
                    "end": existing_end_local.isoformat()
                }
            }
        )

    new_booking = models.Booking(
        room_id=booking.room_id,
        title=booking.title,
        booked_by=booking.booked_by,
        attendees=booking.attendees,
        start_utc=start_utc,
        end_utc=end_utc
    )

    db.add(new_booking)
    db.commit()
    db.refresh(new_booking)

    return new_booking

@app.get("/bookings")
def get_bookings(date: date = Query(...), db: Session = Depends(get_db)):
    INDIA_TZ = ZoneInfo("Asia/Kolkata")

    local_start = datetime.combine(date, time.min).replace(tzinfo=INDIA_TZ)
    local_end = local_start + timedelta(days=1)

    start_utc = local_start.astimezone(timezone.utc)
    end_utc = local_end.astimezone(timezone.utc)

    bookings = (
        db.query(models.Booking)
        .filter(
            models.Booking.start_utc < end_utc,
            models.Booking.end_utc > start_utc
        )
        .order_by(models.Booking.start_utc.asc())
        .all()
    )

    return bookings

@app.get("/rooms/available", response_model=list[RoomResponse])
def get_available_rooms(
    start: datetime,
    end: datetime,
    attendees: int,
    min_capacity: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db)
):
    if (
        start.tzinfo is None
        or start.utcoffset() is None
        or end.tzinfo is None
        or end.utcoffset() is None
    ):
        raise HTTPException(status_code=400, detail="Timestamp must include timezone offset")

    if start >= end:
        raise HTTPException(status_code=400, detail="Start time must be before end time")

    if attendees < 1:
        raise HTTPException(status_code=400, detail="There must be at least 1 attendee")

    start_utc = start.astimezone(timezone.utc)
    end_utc = end.astimezone(timezone.utc)

    room_query = db.query(models.Room).filter(models.Room.capacity >= attendees)

    if min_capacity is not None:
        room_query = room_query.filter(models.Room.capacity >= min_capacity)

    rooms = room_query.all()

    available_rooms = []

    for room in rooms:
        existing_booking = (
            db.query(models.Booking)
            .filter(
                models.Booking.room_id == room.id,
                models.Booking.start_utc < end_utc,
                models.Booking.end_utc > start_utc
            )
            .first()
        )

        if existing_booking is None:
            available_rooms.append(room)

    return available_rooms

@app.get("/bookings/{booking_id}")
def get_booking(booking_id: int, db: Session = Depends(get_db)):
    booking = db.query(models.Booking).filter(models.Booking.id == booking_id).first()

    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    return booking

@app.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: int, db: Session = Depends(get_db)):
    booking = db.query(models.Booking).filter(models.Booking.id == booking_id).first()

    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    db.delete(booking)
    db.commit()

    return

# Looked-up-then-written on the same db session; this leaves the same read-then-write
# race already present in create_booking, and fixing only the edit path would be
# inconsistent — out of scope for this story.
@app.put("/bookings/{booking_id}")
def update_booking(booking_id: int, booking: BookingUpdate, db: Session = Depends(get_db)):
    booking_obj = db.query(models.Booking).filter(models.Booking.id == booking_id).first()

    if booking_obj is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    room = db.query(models.Room).filter(models.Room.id == booking.room_id).first()

    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    start_utc, end_utc, start_local = validate_booking_window(room, booking.start, booking.end, booking.attendees)

    existing_booking = find_conflicting_booking(db, booking.room_id, start_utc, end_utc, exclude_booking_id=booking_id)

    if existing_booking:
        INDIA_TZ = ZoneInfo("Asia/Kolkata")

        existing_start_local = (
            existing_booking.start_utc
            .replace(tzinfo=timezone.utc)
            .astimezone(INDIA_TZ)
        )

        existing_end_local = (
            existing_booking.end_utc
            .replace(tzinfo=timezone.utc)
            .astimezone(INDIA_TZ)
        )

        raise HTTPException(
            status_code=409,
            detail={
                "message": "Room is already booked for this slot",
                "conflict": {
                    "id": existing_booking.id,
                    "title": existing_booking.title,
                    "start": existing_start_local.isoformat(),
                    "end": existing_end_local.isoformat()
                }
            }
        )

    booking_obj.room_id = booking.room_id
    booking_obj.title = booking.title
    booking_obj.booked_by = booking.booked_by
    booking_obj.attendees = booking.attendees
    booking_obj.start_utc = start_utc
    booking_obj.end_utc = end_utc

    db.commit()
    db.refresh(booking_obj)

    return booking_obj