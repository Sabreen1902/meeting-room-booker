import { createContext, useContext, useEffect, useState } from "react";

const API_URL = "http://localhost:8000";

const BookingsContext = createContext();

export function BookingsProvider({ children }) {
  const [rooms, setRooms] = useState([]);
  const [bookings, setBookings] = useState([]);

  const [roomsLoading, setRoomsLoading] = useState(true);
  const [loading, setLoading] = useState(false);

  const [error, setError] = useState("");

  // Get all rooms
  async function fetchRooms() {
    setRoomsLoading(true);

    try {
      const response = await fetch(`${API_URL}/rooms`);

      if (!response.ok) {
        throw new Error("Could not load rooms");
      }

      const data = await response.json();
      setRooms(data);
    } catch (error) {
      console.error(error);
      setRooms([]);
      setError("Could not load rooms");
    } finally {
      setRoomsLoading(false);
    }
  }

  // Get bookings for a particular date
  async function fetchBookings(date) {
    if (!date) {
      setBookings([]);
      return;
    }

    setLoading(true);
    setError("");

    try {
      const response = await fetch(
        `${API_URL}/bookings?date=${encodeURIComponent(date)}`
      );

      if (!response.ok) {
        throw new Error("Could not load bookings");
      }

      const data = await response.json();
      setBookings(data);
    } catch (error) {
      console.error(error);
      setBookings([]);
      setError(error.message);
    } finally {
      setLoading(false);
    }
  }

  // Create a new booking
  async function createBooking(bookingData) {
    setError("");

    try {
      const response = await fetch(`${API_URL}/bookings`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(bookingData)
      });

      const data = await response.json();

      if (!response.ok) {
        const error = new Error(
          data.detail?.message || data.detail || "Booking failed"
        );

        error.status = response.status;
        error.response = data;

        throw error;
      }

      return data;
    } catch (error) {
      console.error(error);

      if (!error.status) {
        throw new Error("Failed to connect to the server");
      }

      throw error;
    }
  }

  // Update an existing booking
  async function updateBooking(id, bookingData) {
    setError("");

    try {
      const response = await fetch(`${API_URL}/bookings/${id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(bookingData)
      });

      const data = await response.json();

      if (!response.ok) {
        const error = new Error(
          data.detail?.message || data.detail || "Booking update failed"
        );

        error.status = response.status;
        error.response = data;

        throw error;
      }

      return data;
    } catch (error) {
      console.error(error);

      if (!error.status) {
        throw new Error("Failed to connect to the server");
      }

      throw error;
    }
  }

  // Delete a booking
  async function deleteBooking(id) {
    setError("");

    try {
      const response = await fetch(`${API_URL}/bookings/${id}`, {
        method: "DELETE"
      });

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || "Could not delete booking");
      }
    } catch (error) {
      console.error(error);
      throw error;
    }
  }

  // Load rooms when application starts
  useEffect(() => {
    fetchRooms();
  }, []);

  return (
    <BookingsContext.Provider
      value={{
        rooms,
        bookings,
        roomsLoading,
        loading,
        error,
        setError,
        fetchRooms,
        fetchBookings,
        createBooking,
        updateBooking,
        deleteBooking
      }}
    >
      {children}
    </BookingsContext.Provider>
  );
}

export function useBookings(date) {
  const context = useContext(BookingsContext);

  if (!context) {
    throw new Error(
      "useBookings must be used inside BookingsProvider"
    );
  }

  // Automatically load bookings when the date changes
  useEffect(() => {
    context.fetchBookings(date);
  }, [date]);

  return context;
}