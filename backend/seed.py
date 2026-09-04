from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from app.database import SessionLocal
from app import models


def seed_database():
    db = SessionLocal()

    try:
        india_timezone = ZoneInfo("Asia/Kolkata")
        today = datetime.now(india_timezone).date()

        rooms_data = [
            ("Room A", 4),
            ("Room B", 8),
            ("Room C", 20),
            ("Room D", 12),
            ("Room E", 16)
        ]

        rooms = {}

        for name, capacity in rooms_data:
            room = db.query(models.Room).filter(
                models.Room.name.ilike(name)
            ).first()

            if room is None:
                room = models.Room(
                    name=name,
                    capacity=capacity
                )
                db.add(room)
                db.commit()
                db.refresh(room)

            rooms[name] = room

        start1 = datetime.combine(
            today,
            time(10, 0),
            tzinfo=india_timezone
        )

        end1 = start1 + timedelta(hours=1)

        start2 = datetime.combine(
            today,
            time(14, 0),
            tzinfo=india_timezone
        )

        end2 = start2 + timedelta(hours=1, minutes=30)

        booking1 = db.query(models.Booking).filter(
            models.Booking.room_id == rooms["Room A"].id,
            models.Booking.title == "Team Meeting",
            models.Booking.booked_by == "Deeksha"
        ).first()

        if booking1 is None:
            booking1 = models.Booking(
                room_id=rooms["Room A"].id,
                title="Team Meeting",
                booked_by="Deeksha",
                attendees=3,
                start_utc=start1.astimezone(
                    ZoneInfo("UTC")
                ).replace(tzinfo=None),
                end_utc=end1.astimezone(
                    ZoneInfo("UTC")
                ).replace(tzinfo=None)
            )

            db.add(booking1)

        booking2 = db.query(models.Booking).filter(
            models.Booking.room_id == rooms["Room B"].id,
            models.Booking.title == "Project Discussion",
            models.Booking.booked_by == "Team"
        ).first()

        if booking2 is None:
            booking2 = models.Booking(
                room_id=rooms["Room B"].id,
                title="Project Discussion",
                booked_by="Team",
                attendees=6,
                start_utc=start2.astimezone(
                    ZoneInfo("UTC")
                ).replace(tzinfo=None),
                end_utc=end2.astimezone(
                    ZoneInfo("UTC")
                ).replace(tzinfo=None)
            )

            db.add(booking2)

        db.commit()

        print("Database seeded successfully!")
        print("Created/checked 5 rooms.")
        print("Created/checked 2 bookings for today.")

    finally:
        db.close()


if __name__ == "__main__":
    seed_database()