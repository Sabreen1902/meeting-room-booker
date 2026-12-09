import {
  BrowserRouter,
  Routes,
  Route
} from "react-router-dom";

import Calendar from "./Calendar";
import Booking from "./Booking";

import {BookingsProvider} from "./BookingsContext";

import "./App.css";

function App() {
  return (
    <BrowserRouter>

      <BookingsProvider>

        <Routes>

          <Route path="/" element={<Calendar />} />

          <Route path="/book" element={<Booking />}/>

          <Route path="/book/:bookingId" element={<Booking />}/>

        </Routes>

      </BookingsProvider>

    </BrowserRouter>
  );
}

export default App;