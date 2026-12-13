import os
import threading
import uuid
from datetime import datetime, timedelta, timezone


class DynamoDBService:
    """AWS DynamoDB adapter with an in-memory fallback for local preview."""

    def __init__(self, config):
        self.enabled = bool(config.get("ENABLE_AWS"))
        self.region = config.get("AWS_REGION", "ap-south-1")
        self.endpoint = config.get("DYNAMODB_ENDPOINT_URL") or None
        self._lock = threading.RLock()
        self._data = {
            "users": {},
            "routes": {},
            "tracking": {},
            "subscriptions": {},
            "history": {},
            "seat_locks": {},
            "bookings": {},
            "payments": {},
            "search_history": {},
        }
        self._alert_cache = {}
        self.db = None
        if self.enabled:
            try:
                import boto3
                kwargs = {"region_name": self.region}
                if self.endpoint:
                    kwargs["endpoint_url"] = self.endpoint
                self.db = boto3.resource("dynamodb", **kwargs)
            except Exception:
                self.db = None

    def put_user(self, user):
        with self._lock:
            self._data["users"][user["Email"].lower()] = dict(user)
        if self.db:
            self.db.Table("Users").put_item(Item=user)
        return user

    def get_user_by_email(self, email):
        with self._lock:
            return dict(self._data["users"].get(email.lower(), {})) if email else None

    def put_route(self, route):
        with self._lock:
            self._data["routes"][route["BusID"]] = dict(route)
        if self.db:
            self.db.Table("BusRoutes").put_item(Item=route)

    def get_routes(self):
        with self._lock:
            return [dict(route) for route in self._data["routes"].values()]

    def get_route(self, bus_id):
        with self._lock:
            route = self._data["routes"].get(bus_id)
            return dict(route) if route else None

    def put_tracking(self, record):
        with self._lock:
            self._data["tracking"].setdefault(record["BusID"], []).append(dict(record))
        if self.db:
            self.db.Table("BusTracking").put_item(Item=record)

    def get_latest_tracking(self, bus_id=None):
        with self._lock:
            if bus_id:
                records = self._data["tracking"].get(bus_id, [])
                return dict(records[-1]) if records else None
            result = {}
            for route_id, records in self._data["tracking"].items():
                if records:
                    result[route_id] = dict(records[-1])
            return result

    def put_subscription(self, subscription):
        with self._lock:
            key = f"{subscription['UserID']}:{subscription['BusID']}"
            self._data["subscriptions"][key] = dict(subscription)
        if self.db:
            self.db.Table("Subscriptions").put_item(Item=subscription)

    def get_subscriptions(self, user_id):
        with self._lock:
            return [dict(value) for key, value in self._data["subscriptions"].items()
                    if key.startswith(f"{user_id}:")]

    def remove_subscription(self, user_id, bus_id):
        with self._lock:
            self._data["subscriptions"].pop(f"{user_id}:{bus_id}", None)
        if self.db:
            self.db.Table("Subscriptions").delete_item(
                Key={"SubscriptionID": f"{user_id}:{bus_id}"}
            )

    def put_history(self, entry):
        entry.setdefault("HistoryID", str(uuid.uuid4()))
        with self._lock:
            self._data["history"].setdefault(entry["UserID"], []).append(dict(entry))
        if self.db:
            self.db.Table("TravelHistory").put_item(Item=entry)
        return entry

    def get_history(self, user_id):
        with self._lock:
            return [dict(entry) for entry in reversed(self._data["history"].get(user_id, []))]

    def start_tracking_session(self, bus_id, user_id):
        session_id = str(uuid.uuid4())
        record = {"TrackingSessionID": session_id, "BusID": bus_id, "DriverUserID": user_id,
                  "Status": "Active", "StartedAt": datetime.now(timezone.utc).isoformat()}
        self._data.setdefault("sessions", {})[session_id] = record
        return record

    def stop_tracking_session(self, session_id):
        record = self._data.setdefault("sessions", {}).get(session_id)
        if record:
            record["Status"] = "Stopped"
            record["StoppedAt"] = datetime.now(timezone.utc).isoformat()
        return record

    def get_seats(self, trip_id):
        now = datetime.now(timezone.utc)
        seats = []
        for index in range(1, 21):
            seat_number = f"{index:02d}"
            lock = self._data["seat_locks"].get((trip_id, seat_number))
            status = "available"
            if lock:
                expires = datetime.fromisoformat(lock["ExpiresAt"].replace("Z", "+00:00"))
                status = "locked" if expires > now else "available"
            seats.append({"SeatNumber": seat_number, "Status": status})
        for booking in self._data["bookings"].values():
            if booking.get("TripID") == trip_id and booking.get("Status") in {"CONFIRMED", "PENDING"}:
                for seat in seats:
                    if seat["SeatNumber"] in booking.get("SeatNumbers", []):
                        seat["Status"] = "booked" if booking["Status"] == "CONFIRMED" else "temporarily_reserved"
        return seats

    def lock_seats(self, trip_id, seat_numbers, user_id, lock_minutes=10):
        if not seat_numbers:
            raise ValueError("At least one seat is required.")
        unique = list(dict.fromkeys(seat_numbers))
        unavailable = [seat["SeatNumber"] for seat in self.get_seats(trip_id)
                       if seat["SeatNumber"] in unique and seat["Status"] != "available"]
        if unavailable:
            return None, unavailable
        expires = (datetime.now(timezone.utc).replace(microsecond=0) +
                   timedelta(minutes=lock_minutes)).isoformat()
        with self._lock:
            for seat_number in unique:
                self._data["seat_locks"][(trip_id, seat_number)] = {
                    "TripID": trip_id, "SeatNumber": seat_number, "UserID": user_id,
                    "Status": "locked", "ExpiresAt": expires,
                }
        return {"TripID": trip_id, "SeatNumbers": unique, "UserID": user_id,
                "ExpiresAt": expires, "Status": "locked"}, []

    def release_seats(self, trip_id, seat_numbers, user_id=None):
        with self._lock:
            for seat_number in seat_numbers:
                lock = self._data["seat_locks"].get((trip_id, seat_number))
                if lock and (not user_id or lock.get("UserID") == user_id):
                    self._data["seat_locks"].pop((trip_id, seat_number), None)
        return True

    def put_booking(self, booking):
        booking.setdefault("BookingID", str(uuid.uuid4()))
        with self._lock:
            self._data["bookings"][booking["BookingID"]] = dict(booking)
        return booking

    def get_booking(self, booking_id):
        with self._lock:
            booking = self._data["bookings"].get(booking_id)
            return dict(booking) if booking else None

    def get_bookings(self, user_id):
        with self._lock:
            return [dict(value) for value in self._data["bookings"].values()
                    if value.get("UserID") == user_id]

    def put_payment(self, payment):
        payment.setdefault("PaymentID", str(uuid.uuid4()))
        with self._lock:
            self._data["payments"][payment["PaymentID"]] = dict(payment)
        return payment

    def get_payment(self, payment_id):
        with self._lock:
            payment = self._data["payments"].get(payment_id)
            return dict(payment) if payment else None

    def get_payments(self, user_id):
        with self._lock:
            payments = [dict(value) for value in self._data["payments"].values()
                        if value.get("UserID") == user_id]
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
        self._data.setdefault("stops", {})[(bus_id, stop["StopID"])] = dict(stop)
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
        self._data.setdefault("stops", {}).pop((bus_id, stop_id), None)
        return True

    def put_search_history(self, entry):
        entry.setdefault("SearchID", str(uuid.uuid4()))
        entry.setdefault("SearchedAt", datetime.now(timezone.utc).isoformat())
        with self._lock:
            self._data["search_history"][entry["SearchID"]] = dict(entry)
        return entry

    def get_search_history(self, user_id, limit=10):
        with self._lock:
            entries = [dict(entry) for entry in self._data["search_history"].values()
                       if entry.get("UserID") == user_id]
        entries.sort(key=lambda item: item.get("SearchedAt", ""), reverse=True)
        return entries[:limit]

    def clear_search_history(self, user_id):
        with self._lock:
            for search_id, entry in list(self._data["search_history"].items()):
                if entry.get("UserID") == user_id:
                    self._data["search_history"].pop(search_id, None)
