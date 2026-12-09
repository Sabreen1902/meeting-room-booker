from pydantic import BaseModel, ConfigDict, Field

from datetime import datetime

from .models import DEFAULT_ROOM_CAPACITY


class RoomCreate(BaseModel):

    name: str = Field(min_length=1, max_length=50)

    capacity: int = Field(default=DEFAULT_ROOM_CAPACITY, ge=1, le=100)


class RoomResponse(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int

    name: str

    capacity: int


class BookingCreate(BaseModel):

    room_id: int

    title: str = Field(min_length=1, max_length=100)

    booked_by: str = Field(min_length=1, max_length=50)

    attendees: int = Field(ge=1)

    start: datetime

    end: datetime


class BookingUpdate(BookingCreate):
    pass