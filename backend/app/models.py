from sqlalchemy import Column, Integer, String, DateTime, ForeignKey

from .database import Base

DEFAULT_ROOM_CAPACITY = 10


class Room(Base):
    __tablename__ = "rooms"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), nullable=False)
    capacity = Column(Integer, nullable=False, default=DEFAULT_ROOM_CAPACITY)


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False)
    title = Column(String(100), nullable=False)
    booked_by = Column(String(50), nullable=False)
    attendees = Column(Integer, nullable=False)
    start_utc = Column(DateTime, nullable=False)
    end_utc = Column(DateTime, nullable=False)