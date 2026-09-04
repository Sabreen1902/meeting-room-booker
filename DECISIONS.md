# Design Decisions

## 1. Why use `<` instead of `<=` for overlap?

The overlap condition used in the application is:

```text
new.start < existing.end
AND
new.end > existing.start
```

I used `<` instead of `<=` because back-to-back bookings should be allowed.

For example:

```text
Booking 1: 10:00 - 11:00
Booking 2: 11:00 - 12:00
```

These bookings do not overlap because the first booking ends exactly when the second booking starts.

If `<=` were used, the above bookings would be considered overlapping and the second booking would be rejected.

Therefore, using `<` allows back-to-back bookings while still preventing actual overlaps.

---

## 2. Why store bookings in UTC?

Bookings are stored in UTC in the database even though the office currently uses Asia/Kolkata timezone.

The API accepts timestamps with timezone offsets, for example:

```text
2026-09-03T10:00:00+05:30
```

The timestamp is converted to UTC before being stored.

This provides a consistent format for storing and comparing booking times.

For example, a booking at:

```text
10:00 AM Asia/Kolkata
```

is stored as:

```text
04:30 AM UTC
```

If local times were stored directly without timezone handling, comparing times from different timezones could result in incorrect booking times or overlap calculations.

The application therefore stores UTC and converts it back to Asia/Kolkata when displaying bookings.

---

## 3. What happens if two users try to book the same room at the same time?

When a booking request is received, the backend checks the database for an existing booking in the same room whose time overlaps with the requested booking.

The overlap check is:

```text
new.start < existing.end
AND
new.end > existing.start
```

If a conflict is found, the API returns:

```text
409 Conflict
```

and provides information about the conflicting booking.

The frontend then displays the conflict and checks for other available rooms.

The backend is the source of truth for this validation. However, the current implementation does not use a database-level locking or unique constraint specifically for preventing two simultaneous transactions from passing the overlap check at exactly the same moment. Therefore, under a true concurrent race, a double booking could theoretically occur.

For a small application, the current implementation handles normal booking conflicts correctly, but stronger transaction/locking controls would be needed to guarantee protection against simultaneous concurrent requests.