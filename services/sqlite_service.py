import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from threading import RLock


class SQLiteRepository:
    """Local SQLite repository selected by DATABASE_MODE=sqlite."""

    def __init__(self, path="citybus.db"):
        self.path = str(path)
        self._lock = RLock()
        self.cities = []
        self._alert_cache = {}
        self._data = {"subscriptions": {}}
        with sqlite3.connect(self.path) as connection:
            connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS routes (bus_id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tracking (bus_id TEXT NOT NULL, timestamp TEXT NOT NULL,
                data TEXT NOT NULL, PRIMARY KEY (bus_id, timestamp));
            CREATE TABLE IF NOT EXISTS subscriptions (subscription_id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS history (history_id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tracking_sessions (
                session_id TEXT PRIMARY KEY, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id TEXT PRIMARY KEY, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS seat_locks (
                trip_id TEXT NOT NULL, seat_number TEXT NOT NULL, data TEXT NOT NULL,
                PRIMARY KEY (trip_id, seat_number)
            );
            CREATE TABLE IF NOT EXISTS bookings (
                booking_id TEXT PRIMARY KEY, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS stops (
                stop_id TEXT PRIMARY KEY, bus_id TEXT NOT NULL, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS search_history (
                search_id TEXT PRIMARY KEY, data TEXT NOT NULL
            );
            """)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(routes)").fetchall()}
            if "service_type" not in columns:
                connection.execute("ALTER TABLE routes ADD COLUMN service_type TEXT")

    def put_user(self, user):
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT OR REPLACE INTO users(email,data) VALUES (?,?)",
                               (user["Email"].lower(), json.dumps(user)))
        return user

    def get_user_by_email(self, email):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute("SELECT data FROM users WHERE email=?", (email.lower(),)).fetchone()
        return json.loads(row[0]) if row else None

    def put_route(self, route):
        with sqlite3.connect(self.path) as connection:
            service_type = route.get("ServiceType") or route.get("ServiceCategory") or "Ordinary"
            route["ServiceType"] = service_type
            connection.execute(
                "INSERT OR REPLACE INTO routes(bus_id,data,service_type) VALUES (?,?,?)",
                (route["BusID"], json.dumps(route), service_type),
            )

    def get_route(self, bus_id):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute("SELECT data FROM routes WHERE bus_id=?", (bus_id,)).fetchone()
        if not row:
            return None
        route = json.loads(row[0])
        route.setdefault("ServiceType", route.get("ServiceCategory") or "Ordinary")
        return route

    def get_routes(self):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM routes").fetchall()
        routes = []
        for row in rows:
            route = json.loads(row[0])
            route.setdefault("ServiceType", route.get("ServiceCategory") or "Ordinary")
            routes.append(route)
        return routes

    def put_tracking(self, record):
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT OR REPLACE INTO tracking(bus_id,timestamp,data) VALUES (?,?,?)",
                               (record["BusID"], record["TimeStamp"], json.dumps(record)))

    def get_latest_tracking(self, bus_id=None):
        with sqlite3.connect(self.path) as connection:
            if bus_id:
                row = connection.execute(
                    "SELECT data FROM tracking WHERE bus_id=? ORDER BY timestamp DESC LIMIT 1",
                    (bus_id,)
                ).fetchone()
                return json.loads(row[0]) if row else None
            rows = connection.execute(
                "SELECT data FROM tracking WHERE timestamp=(SELECT MAX(timestamp) FROM tracking t2 WHERE t2.bus_id=tracking.bus_id)"
            ).fetchall()
        return {json.loads(row[0])["BusID"]: json.loads(row[0]) for row in rows}

    def put_subscription(self, subscription):
        self._data["subscriptions"][subscription["SubscriptionID"]] = dict(subscription)
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT OR REPLACE INTO subscriptions(subscription_id,data) VALUES (?,?)",
                               (subscription["SubscriptionID"], json.dumps(subscription)))

    def get_subscriptions(self, user_id):
        subscriptions = []
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM subscriptions").fetchall()
        for row in rows:
            item = json.loads(row[0])
            if item["UserID"] == user_id:
                subscriptions.append(item)
        return subscriptions

    def get_all_subscriptions(self):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM subscriptions").fetchall()
        return [json.loads(row[0]) for row in rows]

    def remove_subscription(self, user_id, bus_id):
        subscription_id = f"{user_id}:{bus_id}"
        self._data["subscriptions"].pop(subscription_id, None)
        with sqlite3.connect(self.path) as connection:
            connection.execute("DELETE FROM subscriptions WHERE subscription_id=?", (subscription_id,))

    def put_history(self, entry):
        entry.setdefault("HistoryID", str(uuid.uuid4()))
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT OR REPLACE INTO history(history_id,data) VALUES (?,?)",
                               (entry["HistoryID"], json.dumps(entry)))
        return entry

    def get_history(self, user_id):
        entries = []
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM history").fetchall()
        for row in rows:
            entry = json.loads(row[0])
            if entry["UserID"] == user_id:
                entries.append(entry)
        return list(reversed(entries))

    def start_tracking_session(self, bus_id, user_id):
        session_id = str(uuid.uuid4())
        record = {"TrackingSessionID": session_id, "BusID": bus_id, "DriverUserID": user_id,
                  "Status": "Active", "StartedAt": datetime.now(timezone.utc).isoformat()}
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT OR REPLACE INTO tracking_sessions(session_id,data) VALUES (?,?)",
                               (session_id, json.dumps(record)))
        return record

    def stop_tracking_session(self, session_id):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT data FROM tracking_sessions WHERE session_id=?", (session_id,)
            ).fetchone()
            if not row:
                return None
            record = json.loads(row[0])
            record["Status"] = "Stopped"
            record["StoppedAt"] = datetime.now(timezone.utc).isoformat()
            connection.execute("UPDATE tracking_sessions SET data=? WHERE session_id=?",
                               (json.dumps(record), session_id))
        return record

    def get_seats(self, trip_id):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT data FROM seat_locks WHERE trip_id=?", (trip_id,)
            ).fetchall()
        locks = {json.loads(row[0])["SeatNumber"]: json.loads(row[0]) for row in rows}
        now = datetime.now(timezone.utc)
        seats = []
        for index in range(1, 21):
            seat_number = f"{index:02d}"
            lock = locks.get(seat_number)
            state = "available"
            if lock:
                expires = datetime.fromisoformat(lock["ExpiresAt"].replace("Z", "+00:00"))
                state = "locked" if expires > now and lock.get("Status") == "locked" else "available"
                if expires <= now:
                    state = "available"
            seats.append({"SeatNumber": seat_number, "Status": state})
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM bookings").fetchall()
        for row in rows:
            booking = json.loads(row[0])
            if booking.get("TripID") != trip_id or booking.get("Status") not in {"CONFIRMED", "PENDING"}:
                continue
            for seat in seats:
                if seat["SeatNumber"] in booking.get("SeatNumbers", []):
                    seat["Status"] = "booked" if booking["Status"] == "CONFIRMED" else "temporarily_reserved"
        return seats

    def lock_seats(self, trip_id, seat_numbers, user_id, lock_minutes=10):
        if not seat_numbers:
            raise ValueError("At least one seat is required.")
        unique = list(dict.fromkeys(seat_numbers))
        seats = self.get_seats(trip_id)
        unavailable = [seat["SeatNumber"] for seat in seats
                       if seat["SeatNumber"] in unique and seat["Status"] != "available"]
        if unavailable:
            return None, unavailable
        expires = (datetime.now(timezone.utc).replace(microsecond=0) +
                   timedelta(minutes=lock_minutes)).isoformat()
        with self._lock, sqlite3.connect(self.path) as connection:
            for seat_number in unique:
                record = {
                    "TripID": trip_id, "SeatNumber": seat_number, "UserID": user_id,
                    "Status": "locked", "ExpiresAt": expires,
                }
                connection.execute(
                    "INSERT OR REPLACE INTO seat_locks(trip_id,seat_number,data) VALUES (?,?,?)",
                    (trip_id, seat_number, json.dumps(record)),
                )
        return {"TripID": trip_id, "SeatNumbers": unique, "UserID": user_id,
                "ExpiresAt": expires, "Status": "locked"}, []

    def release_seats(self, trip_id, seat_numbers, user_id=None):
        with sqlite3.connect(self.path) as connection:
            for seat_number in seat_numbers:
                row = connection.execute(
                    "SELECT data FROM seat_locks WHERE trip_id=? AND seat_number=?",
                    (trip_id, seat_number),
                ).fetchone()
                if not row:
                    continue
                record = json.loads(row[0])
                if user_id and record.get("UserID") != user_id:
                    continue
                connection.execute(
                    "DELETE FROM seat_locks WHERE trip_id=? AND seat_number=?",
                    (trip_id, seat_number),
                )
        return True

    def put_booking(self, booking):
        booking.setdefault("BookingID", str(uuid.uuid4()))
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO bookings(booking_id,data) VALUES (?,?)",
                (booking["BookingID"], json.dumps(booking)),
            )
        return booking

    def get_booking(self, booking_id):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT data FROM bookings WHERE booking_id=?", (booking_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def get_bookings(self, user_id):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM bookings").fetchall()
        return [json.loads(row[0]) for row in rows
                if json.loads(row[0]).get("UserID") == user_id]

    def put_payment(self, payment):
        payment.setdefault("PaymentID", str(uuid.uuid4()))
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO payments(payment_id,data) VALUES (?,?)",
                (payment["PaymentID"], json.dumps(payment)),
            )
        return payment

    def get_payment(self, payment_id):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT data FROM payments WHERE payment_id=?", (payment_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def get_payments(self, user_id):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM payments").fetchall()
        payments = [json.loads(row[0]) for row in rows
                    if json.loads(row[0]).get("UserID") == user_id]
        return list(reversed(payments))

    def get_stops(self, bus_id):
        route = self.get_route(bus_id)
        if not route:
            return []
        return sorted(route.get("Stops", []), key=lambda stop: stop.get("Sequence", 999))

    def put_stop(self, bus_id, stop):
        route = self.get_route(bus_id)
        if not route:
            raise ValueError("Unknown bus_id.")
        stop.setdefault("StopID", str(uuid.uuid4()))
        stop.setdefault("Sequence", len(route.get("Stops", [])) + 1)
        stops = route.setdefault("Stops", [])
        existing = next((item for item in stops if item.get("StopID") == stop["StopID"]), None)
        if existing:
            existing.clear()
            existing.update(stop)
        else:
            stops.append(stop)
        route["Stops"] = sorted(stops, key=lambda item: item.get("Sequence", 999))
        self.put_route(route)
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO stops(stop_id,bus_id,data) VALUES (?,?,?)",
                (stop["StopID"], bus_id, json.dumps(stop)),
            )
        return stop

    def remove_stop(self, bus_id, stop_id):
        route = self.get_route(bus_id)
        if not route:
            return False
        stops = [stop for stop in route.get("Stops", []) if stop.get("StopID") != stop_id]
        for index, stop in enumerate(stops, start=1):
            stop["Sequence"] = index
        route["Stops"] = stops
        self.put_route(route)
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "DELETE FROM stops WHERE stop_id=? AND bus_id=?", (stop_id, bus_id)
            )
        return True

    def put_search_history(self, entry):
        entry.setdefault("SearchID", str(uuid.uuid4()))
        entry.setdefault("SearchedAt", datetime.now(timezone.utc).isoformat())
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO search_history(search_id,data) VALUES (?,?)",
                (entry["SearchID"], json.dumps(entry)),
            )
        return entry

    def get_search_history(self, user_id, limit=10):
        entries = []
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT data FROM search_history").fetchall()
        for row in rows:
            entry = json.loads(row[0])
            if entry.get("UserID") == user_id:
                entries.append(entry)
        entries.sort(key=lambda item: item.get("SearchedAt", ""), reverse=True)
        return entries[:limit]

    def clear_search_history(self, user_id):
        entries = self.get_search_history(user_id, limit=1000)
        with sqlite3.connect(self.path) as connection:
            for entry in entries:
                connection.execute(
                    "DELETE FROM search_history WHERE search_id=?",
                    (entry["SearchID"],),
                )
