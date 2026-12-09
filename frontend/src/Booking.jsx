import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useBookings } from "./BookingsContext";
import "./Booking.css";

function Booking() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { bookingId } = useParams();

  const roomFromUrl = searchParams.get("room") || "";
  const dateFromUrl = searchParams.get("date") || "";
  const startFromUrl = searchParams.get("start") || "";

  function calculateEndTime(startTime) {
    if (!startTime) {
      return "";
    }

    const [hours, minutes] = startTime.split(":").map(Number);
    const totalMinutes = hours * 60 + minutes + 60;

    const endHours = Math.floor(totalMinutes / 60);
    const endMinutes = totalMinutes % 60;

    return (
      String(endHours).padStart(2, "0") +
      ":" +
      String(endMinutes).padStart(2, "0")
    );
  }

  const [form, setForm] = useState({
    room_id: roomFromUrl,
    title: "",
    booked_by: "",
    attendees: "",
    date: dateFromUrl,
    start: startFromUrl,
    end: calculateEndTime(startFromUrl)
  });

  const {
    rooms,
    roomsLoading,
    createBooking,
    updateBooking
  } = useBookings(form.date);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [conflict, setConflict] = useState(null);
  const [availableRooms, setAvailableRooms] = useState([]);
  const [availableLoading, setAvailableLoading] = useState(false);
  const [availableError, setAvailableError] = useState("");
  const [minCapacity, setMinCapacity] = useState("");

  useEffect(() => {
    if (!bookingId) {
      return;
    }

    async function loadBooking() {
      try {
        const response = await fetch(
          `http://localhost:8000/bookings/${bookingId}`
        );

        if (!response.ok) {
          throw new Error("Could not load booking");
        }

        const data = await response.json();

        function toKolkata(value, options) {
          let date = String(value).replace(" ", "T");

          if (!date.endsWith("Z") && !date.includes("+")) {
            date += "Z";
          }

          return new Intl.DateTimeFormat(options.locale, {
            ...options,
            timeZone: "Asia/Kolkata"
          }).format(new Date(date));
        }

        const date = toKolkata(data.start_utc, { locale: "en-CA" });

        const start = toKolkata(data.start_utc, {
          locale: "en-IN",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false
        });

        const end = toKolkata(data.end_utc, {
          locale: "en-IN",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false
        });

        setForm({
          room_id: data.room_id,
          title: data.title,
          booked_by: data.booked_by,
          attendees: data.attendees,
          date: date,
          start: start,
          end: end
        });
      } catch (error) {
        console.error(error);
        setError("Could not load booking");
      }
    }

    loadBooking();
  }, [bookingId]);

  const visibleRooms = rooms.filter(
    (room) =>
      !minCapacity ||
      room.capacity >= Number(minCapacity) ||
      String(room.id) === String(form.room_id)
  );

  function handleChange(event) {
    const name = event.target.name;
    const value = event.target.value;

    setForm({
      ...form,
      [name]: value
    });

    setError("");
    setSuccess("");
    setConflict(null);
    setAvailableRooms([]);
    setAvailableError("");
  }

  function timeToMinutes(time) {
    const [hours, minutes] = time.split(":").map(Number);
    return hours * 60 + minutes;
  }

  function validateForm() {
    if (!form.room_id) {
      return "Please select a room";
    }

    if (!form.title.trim()) {
      return "Please enter a title";
    }

    if (!form.booked_by.trim()) {
      return "Please enter your name";
    }

    if (!form.attendees || Number(form.attendees) < 1) {
      return "Attendees must be at least 1";
    }

    if (!form.date) {
      return "Please select a date";
    }

    if (!form.start) {
      return "Please select a start time";
    }

    if (!form.end) {
      return "Please select an end time";
    }

    const startMinutes = timeToMinutes(form.start);
    const endMinutes = timeToMinutes(form.end);

    if (startMinutes >= endMinutes) {
      return "Start time must be before end time";
    }

    const duration = endMinutes - startMinutes;

    if (duration < 15) {
      return "Booking must be at least 15 minutes";
    }

    if (duration > 240) {
      return "Booking cannot exceed 4 hours";
    }

    if (startMinutes < 540 || endMinutes > 1080) {
      return "Booking must be within office hours (09:00-18:00)";
    }

    return "";
  }

  function createIndiaTime(date, time) {
    return date + "T" + time + ":00+05:30";
  }

  async function findAvailableRooms() {
    setAvailableLoading(true);
    setAvailableError("");
    setAvailableRooms([]);

    try {
      const start = createIndiaTime(form.date, form.start);
      const end = createIndiaTime(form.date, form.end);

      const url =
        "http://localhost:8000/rooms/available" +
        "?start=" +
        encodeURIComponent(start) +
        "&end=" +
        encodeURIComponent(end) +
        "&attendees=" +
        Number(form.attendees || 1) +
        (Number.isInteger(Number(minCapacity)) && Number(minCapacity) >= 1
          ? "&min_capacity=" + Number(minCapacity)
          : "");

      const response = await fetch(url);

      let data = {};

      try {
        data = await response.json();
      } catch {
        data = {};
      }

      if (!response.ok) {
        if (typeof data.detail === "string") {
          setAvailableError(data.detail);
        } else {
          setAvailableError("Could not find available rooms");
        }

        return;
      }

      setAvailableRooms(data);
    } catch (error) {
      console.log(error);
      setAvailableError("Could not connect to the server");
    } finally {
      setAvailableLoading(false);
    }
  }

  function formatDateTime(value) {
    const date = new Date(value);

    if (isNaN(date.getTime())) {
      return "Invalid time";
    }

    return new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true
    }).format(date);
  }

  async function handleSubmit(event) {
    event.preventDefault();

    setError("");
    setSuccess("");
    setConflict(null);
    setAvailableRooms([]);
    setAvailableError("");

    const validationError = validateForm();

    if (validationError) {
      setError(validationError);
      return;
    }

    setSubmitting(true);

    try {
      const start = createIndiaTime(form.date, form.start);
      const end = createIndiaTime(form.date, form.end);

      const bookingData = {
        room_id: Number(form.room_id),
        title: form.title.trim(),
        booked_by: form.booked_by.trim(),
        attendees: Number(form.attendees),
        start: start,
        end: end
      };

      if (bookingId) {
        await updateBooking(bookingId, bookingData);
        setSuccess("Booking updated successfully!");
      } else {
        await createBooking(bookingData);
        setSuccess("Booking created successfully!");
      }

      setTimeout(() => {
        navigate("/?date=" + form.date);
      }, 700);
    } catch (error) {
      if (error.status === 409) {
        const detail = error.response?.detail;

        if (detail) {
          setConflict(detail);
        } else {
          setConflict({
            message: "Room is already booked"
          });
        }

        await findAvailableRooms();
      } else {
        setError(
          error.message ||
          "Could not create booking"
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (roomsLoading) {
    return (
      <div className="booking-page">
        <div className="booking-card">
          <p className="loading-text">
            Loading rooms...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="booking-page">
      <div className="booking-card">

        <div className="booking-header">
          <div>
            <h1>{bookingId ? "Edit Booking" : "New Booking"}</h1>
            <p>{bookingId ? "Update meeting room booking" : "Book a meeting room"}</p>
          </div>

          <button
            type="button"
            className="close-button"
            onClick={() => navigate("/")}
          >
            ×
          </button>
        </div>

        {error && (
          <div className="booking-error">
            {error}
          </div>
        )}

        {success && (
          <div className="booking-success">
            {success}
          </div>
        )}

        {conflict && (
          <div className="conflict-box">
            <h3>Room is already booked</h3>

            <p>
              {conflict.message ||
                "The selected room is not available for this time."}
            </p>

            {conflict.conflict && (
              <div className="conflict-details">
                <strong>Existing Booking</strong>

                <span>
                  Title: {conflict.conflict.title}
                </span>

                <span>
                  Start:{" "}
                  {formatDateTime(
                    conflict.conflict.start
                  )}
                </span>

                <span>
                  End:{" "}
                  {formatDateTime(
                    conflict.conflict.end
                  )}
                </span>
              </div>
            )}

            <div className="available-section">
              <strong>
                Available rooms for this time:
              </strong>

              {availableLoading && (
                <p>
                  Finding available rooms...
                </p>
              )}

              {availableError && (
                <p className="booking-error">
                  {availableError}
                </p>
              )}

              {!availableLoading &&
                !availableError &&
                availableRooms.length > 0 && (
                  <div className="available-rooms">
                    {availableRooms.map((room) => (
                      <button
                        type="button"
                        key={room.id}
                        onClick={() => {
                          setForm({
                            ...form,
                            room_id: String(room.id)
                          });

                          setConflict(null);
                          setAvailableRooms([]);
                          setAvailableError("");
                          setError("");
                        }}
                      >
                        {room.name} - Capacity {room.capacity}
                      </button>
                    ))}
                  </div>
                )}

              {!availableLoading &&
                !availableError &&
                availableRooms.length === 0 && (
                  <p>
                    No other rooms are available
                    for this time.
                  </p>
                )}
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit}>

          <label>Minimum capacity (optional)</label>

          <input
            type="number"
            min="1"
            value={minCapacity}
            onChange={(event) => setMinCapacity(event.target.value)}
            placeholder="Any"
          />

          <label>Room</label>

          <select
            name="room_id"
            value={form.room_id}
            onChange={handleChange}
            required
          >
            <option value="">
              Select room
            </option>

            {visibleRooms.map((room) => (
              <option
                key={room.id}
                value={room.id}
              >
                {room.name} - Capacity {room.capacity}
              </option>
            ))}
          </select>

          {minCapacity &&
            rooms.length > 0 &&
            !rooms.some((room) => room.capacity >= Number(minCapacity)) && (
              <p className="booking-error">
                No rooms have a capacity of {minCapacity} or more.
              </p>
            )}

          <label>Title</label>

          <input
            type="text"
            name="title"
            value={form.title}
            onChange={handleChange}
            placeholder="Team Meeting"
            required
          />

          <label>Booked By</label>

          <input
            type="text"
            name="booked_by"
            value={form.booked_by}
            onChange={handleChange}
            placeholder="Your name"
            required
          />

          <label>Attendees</label>

          <input
            type="number"
            name="attendees"
            min="1"
            value={form.attendees}
            onChange={handleChange}
            placeholder="Number of attendees"
            required
          />

          <label>Date</label>

          <input
            type="date"
            name="date"
            value={form.date}
            onChange={handleChange}
            required
          />

          <div className="booking-times">

            <div>
              <label>Start</label>

              <input
                type="time"
                name="start"
                value={form.start}
                onChange={handleChange}
                required
              />
            </div>

            <div>
              <label>End</label>

              <input
                type="time"
                name="end"
                value={form.end}
                onChange={handleChange}
                required
              />
            </div>

          </div>

          <div className="booking-actions">

            <button
              type="button"
              className="cancel-button"
              onClick={() => navigate("/")}
            >
              Cancel
            </button>

            <button
              type="submit"
              className="submit-button"
              disabled={submitting}
            >
              {bookingId
                ? (submitting ? "Saving..." : "Save Changes")
                : (submitting ? "Booking..." : "Book Meeting")}
            </button>

          </div>

        </form>
      </div>
    </div>
  );
}

export default Booking;