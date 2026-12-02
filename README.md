# Meeting Room Booker

A full-stack meeting room booking application built using FastAPI, SQLite, SQLAlchemy, React, Vite, and React Router.

## Tech Stack

- **Backend:** Python, FastAPI, SQLAlchemy, SQLite, Pydantic
- **Frontend:** React, Vite, React Router, CSS
- **Testing:** Pytest

## Features

- View meeting rooms and bookings
- Navigate between dates
- Create and delete bookings
- Prevent overlapping bookings
- Allow back-to-back bookings
- Check room availability
- Suggest alternative rooms when a booking conflicts
- Validate office hours, duration, and room capacity
- Store booking times in UTC and display them in India timezone
- Display daily booking count summary in the calendar header (Capstone Enhancement)
## Setup

### Backend

```bash
cd backend
python -m venv venv
```

Activate the virtual environment.

**Windows:**

```bash
venv\Scripts\activate
```

**macOS/Linux:**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### Seed Database

Run:

```bash
python seed.py
```

This creates 5 sample rooms and 2 sample bookings for the current date.

### Start Backend

```bash
uvicorn app.main:app --reload
```

Backend:

```text
http://localhost:8000
```

API documentation:

```text
http://localhost:8000/docs
```

## Frontend

Open a new terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend:

```text
http://localhost:5173
```

## Run Tests

From the backend directory:

```bash
pytest -q
```

Expected result:

```text
12 passed
```

## 🎓 Capstone Project Details
- **Feature Enhancement:** Added live daily booking count summary in the calendar header.
- **SDLC Coverage:** Requirements analysis (GitHub Issues), AI-assisted development, Git version control, and automated testing (13/13 passing `pytest` tests).

## Booking Rules

- Office hours: **09:00–18:00 Asia/Kolkata**
- Minimum booking duration: **15 minutes**
- Maximum booking duration: **4 hours**
- Attendees cannot exceed room capacity
- Timestamps must include a timezone offset
- Overlapping bookings in the same room are not allowed
- Back-to-back bookings are allowed

## Project Structure

```text
backend/
├── app/
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   └── schemas.py
├── tests/
│   └── test_bookings.py
├── seed.py
└── requirements.txt

frontend/
├── src/
│   ├── App.jsx
│   ├── Booking.jsx
│   ├── Calendar.jsx
│   ├── BookingsContext.jsx
│   └── ...
└── package.json
```
## Screenshot
![Meeting Room Booker](Screenshot.png)