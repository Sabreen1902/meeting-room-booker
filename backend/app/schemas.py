from pydantic import BaseModel, Field

from datetime import datetime


class RoomCreate(BaseModel):

    name: str = Field(min_length=1, max_length=50)

    capacity: int = Field(ge=1, le=100)


class BookingCreate(BaseModel):

    room_id: int

    title: str = Field(min_length=1, max_length=100)

    booked_by: str = Field(min_length=1, max_length=50)

    attendees: int = Field(ge=1)

    start: datetime

    end: datetime