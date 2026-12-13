from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session
from datetime import datetime, timezone
import time
import uuid
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from services.tracking_service import (
    estimate_arrival_minutes,
    find_nearest_stop,
    validate_gps,
)
from config import SERVICE_TYPES

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")
_RATE_LIMIT = {}


def rate_limit(limit=60, window=60):
    ip = request.remote_addr or "unknown"
    now = time.time()
    bucket = _RATE_LIMIT.setdefault(ip, [])
    bucket[:] = [timestamp for timestamp in bucket if now - timestamp < window]
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def google_maps_request(endpoint, params, timeout=15):
    key = current_app.config.get("GOOGLE_MAPS_SERVER_KEY", "")
    if not key:
        return None, "Google Maps server API key is not configured."
    params = dict(params)
    params["key"] = key
    request_obj = Request(
        f"https://maps.googleapis.com/maps/api/{endpoint}?{urlencode(params)}",
        headers={"Accept": "application/json", "User-Agent": "MAGIC-BUS/1.0"},
    )
    try:
        with urlopen(request_obj, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        return None, f"Google Maps request failed: {error}"
    status = payload.get("status")
    if status not in {"OK", "ZERO_RESULTS"}:
        return None, payload.get("error_message") or f"Google Maps returned {status}."
    return payload, None


@api_bp.route("/auth/register", methods=["POST"])
def api_register():
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email", "")).strip().lower()
    full_name = str(payload.get("full_name", "")).strip()
    password = str(payload.get("password", ""))
    phone = str(payload.get("phone", "")).strip()
    if not email or "@" not in email or not full_name or len(password) < 8:
        return jsonify({"error": "Valid name, email and an 8-character password are required."}), 400
    database = current_app.extensions["database"]
    if database.get_user_by_email(email):
        return jsonify({"error": "An account with this email already exists."}), 409
    from werkzeug.security import generate_password_hash
    user = {
        "UserID": str(uuid.uuid4()), "FullName": full_name, "Email": email,
        "Phone": phone, "PasswordHash": generate_password_hash(password),
        "Role": "passenger", "AssignedBusID": "",
        "CreatedAt": datetime.now(timezone.utc).isoformat(),
    }
    database.put_user(user)
    return jsonify({"user_id": user["UserID"], "email": email, "role": "passenger"}), 201


@api_bp.route("/auth/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    from werkzeug.security import check_password_hash
    user = current_app.extensions["database"].get_user_by_email(email)
    if not user or not check_password_hash(user["PasswordHash"], password):
        return jsonify({"error": "Invalid email or password."}), 401
    session.clear()
    session["user_id"] = user["UserID"]
    session["full_name"] = user["FullName"]
    session["email"] = user["Email"]
    session["phone"] = user["Phone"]
    session["role"] = user.get("Role", "passenger")
    session["assigned_bus_id"] = user.get("AssignedBusID", "")
    return jsonify({"user_id": user["UserID"], "role": session["role"]})


@api_bp.route("/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"status": "logged_out"})


@api_bp.route("/trips/<trip_id>/seats", methods=["GET"])
def trip_seats(trip_id):
    trip_id = trip_id.upper()
    database = current_app.extensions["database"]
    if not database.get_route(trip_id):
        return jsonify({"error": "Unknown trip_id."}), 404
    return jsonify({"trip_id": trip_id, "seats": database.get_seats(trip_id)})


@api_bp.route("/seats/lock", methods=["POST"])
def seats_lock():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    trip_id = str(payload.get("trip_id") or payload.get("bus_id") or "").strip().upper()
    seat_numbers = payload.get("seat_numbers") or []
    if isinstance(seat_numbers, str):
        seat_numbers = [seat_numbers]
    lock, unavailable = current_app.extensions["database"].lock_seats(
        trip_id, [str(seat).upper() for seat in seat_numbers],
        session["user_id"],
    )
    if unavailable:
        return jsonify({"error": "One or more seats are unavailable.", "unavailable": unavailable}), 409
    if not lock:
        return jsonify({"error": "At least one seat is required."}), 400
    return jsonify(lock), 201


@api_bp.route("/seats/release", methods=["POST"])
def seats_release():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    trip_id = str(payload.get("trip_id") or payload.get("bus_id") or "").strip().upper()
    seat_numbers = payload.get("seat_numbers") or []
    if isinstance(seat_numbers, str):
        seat_numbers = [seat_numbers]
    current_app.extensions["database"].release_seats(
        trip_id, [str(seat).upper() for seat_number in seat_numbers for seat in [seat_number]],
        session["user_id"],
    )
    return jsonify({"status": "released", "trip_id": trip_id, "seat_numbers": seat_numbers})


@api_bp.route("/bookings", methods=["POST"])
def create_booking():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    trip_id = str(payload.get("trip_id") or payload.get("bus_id") or "").strip().upper()
    seat_numbers = payload.get("seat_numbers") or []
    if isinstance(seat_numbers, str):
        seat_numbers = [seat_numbers]
    seat_numbers = [str(seat).upper() for seat in seat_numbers]
    database = current_app.extensions["database"]
    route = database.get_route(trip_id)
    if not route:
        return jsonify({"error": "Unknown trip_id."}), 404
    seats = database.get_seats(trip_id)
    locked = [seat["SeatNumber"] for seat in seats
              if seat["SeatNumber"] in seat_numbers and seat["Status"] == "locked"]
    if not seat_numbers or len(locked) != len(seat_numbers):
        return jsonify({"error": "Seats must be locked before booking."}), 409
    passengers = payload.get("passengers") or []
    if not passengers:
        passengers = [{"Name": session.get("full_name", ""), "Age": payload.get("age"),
                       "Phone": payload.get("phone") or session.get("phone", ""),
                       "Email": payload.get("email") or session.get("email", "")}]
    booking = {
        "BookingID": str(uuid.uuid4()),
        "PNR": "PNR" + uuid.uuid4().hex[:10].upper(),
        "UserID": session["user_id"],
        "TripID": trip_id,
        "BusNumber": route["BusNumber"],
        "Operator": route["Operator"],
        "Source": route["Source"],
        "Destination": route["Destination"],
        "SeatNumbers": seat_numbers,
        "Passengers": passengers,
        "FareBreakdown": {"Seats": len(seat_numbers), "Amount": len(seat_numbers) * 500},
        "PaymentStatus": "PENDING",
        "Status": "PENDING_PAYMENT",
        "CreatedAt": datetime.now(timezone.utc).isoformat(),
    }
    database.put_booking(booking)
    return jsonify(booking), 201


@api_bp.route("/bookings/<booking_id>", methods=["GET"])
def get_booking(booking_id):
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    booking = current_app.extensions["database"].get_booking(booking_id)
    if not booking or booking["UserID"] != session["user_id"]:
        return jsonify({"error": "Booking not found."}), 404
    return jsonify(booking)


@api_bp.route("/users/me/bookings", methods=["GET"])
def my_bookings():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    return jsonify(current_app.extensions["database"].get_bookings(session["user_id"]))


@api_bp.route("/bookings/<booking_id>/cancel", methods=["POST"])
def cancel_booking(booking_id):
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    database = current_app.extensions["database"]
    booking = database.get_booking(booking_id)
    if not booking or booking["UserID"] != session["user_id"]:
        return jsonify({"error": "Booking not found."}), 404
    if booking["Status"] == "CANCELLED":
        return jsonify(booking)
    booking["Status"] = "CANCELLED"
    booking["PaymentStatus"] = "REFUND_PENDING" if booking["PaymentStatus"] == "PAID" else "NOT_PAID"
    booking["CancelledAt"] = datetime.now(timezone.utc).isoformat()
    database.put_booking(booking)
    database.release_seats(booking["TripID"], booking["SeatNumbers"], booking["UserID"])
    return jsonify(booking)


@api_bp.route("/payments/create", methods=["POST"])
def create_payment():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    booking_id = str(payload.get("booking_id", "")).strip()
    database = current_app.extensions["database"]
    booking = database.get_booking(booking_id)
    if not booking or booking["UserID"] != session["user_id"]:
        return jsonify({"error": "Booking not found."}), 404
    payment = {
        "PaymentID": str(uuid.uuid4()),
        "BookingID": booking_id,
        "UserID": session["user_id"],
        "Amount": booking["FareBreakdown"]["Amount"],
        "Currency": "INR",
        "Mode": "sandbox",
        "Status": "CREATED",
        "CreatedAt": datetime.now(timezone.utc).isoformat(),
    }
    database.put_payment(payment)
    return jsonify(payment), 201


def verify_payment_record(database, booking_id, payment_id=None):
    booking = database.get_booking(booking_id)
    if not booking:
        return None, "Booking not found."
    payment = database.get_payment(payment_id) if payment_id else None
    if payment and payment["BookingID"] != booking_id:
        return None, "Payment does not match the booking."
    if payment:
        payment["Status"] = "VERIFIED"
        payment["VerifiedAt"] = datetime.now(timezone.utc).isoformat()
        database.put_payment(payment)
    booking["Status"] = "CONFIRMED"
    booking["PaymentStatus"] = "PAID"
    booking["ConfirmedAt"] = datetime.now(timezone.utc).isoformat()
    database.put_booking(booking)
    database.release_seats(booking["TripID"], booking["SeatNumbers"], booking["UserID"])
    return booking, None


@api_bp.route("/payments/verify", methods=["POST"])
def verify_payment():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    booking_id = str(payload.get("booking_id", "")).strip()
    payment_id = str(payload.get("payment_id", "")).strip()
    database = current_app.extensions["database"]
    booking = database.get_booking(booking_id)
    if not booking or booking["UserID"] != session["user_id"]:
        return jsonify({"error": "Booking not found."}), 404
    if not payload.get("sandbox") and not payload.get("provider_payment_id"):
        return jsonify({"error": "Sandbox verification or a provider payment reference is required."}), 400
    booking, error = verify_payment_record(database, booking_id, payment_id or None)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"payment_status": "VERIFIED", "booking": booking})


@api_bp.route("/users/me/payments", methods=["GET"])
def my_payments():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    return jsonify(current_app.extensions["database"].get_payments(session["user_id"]))


@api_bp.route("/payments/webhook", methods=["POST"])
def payment_webhook():
    payload = request.get_json(silent=True) or {}
    if not payload.get("sandbox"):
        return jsonify({"error": "Only sandbox webhooks are enabled in this build."}), 503
    booking_id = str(payload.get("booking_id", "")).strip()
    payment_id = str(payload.get("payment_id", "")).strip()
    booking, error = verify_payment_record(
        current_app.extensions["database"], booking_id, payment_id or None
    )
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"status": "verified", "booking_id": booking["BookingID"]})


@api_bp.route("/track", methods=["POST"])
def track():
    if not rate_limit(30, 60):
        return jsonify({"error": "Too many GPS updates."}), 429
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON body is required."}), 400

    bus_id = str(payload.get("bus_id", "")).strip().upper()
    if not bus_id:
        return jsonify({"error": "bus_id is required."}), 400

    try:
        latitude, longitude = validate_gps(
            payload.get("latitude"), payload.get("longitude"), payload.get("timestamp")
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    timestamp_text = payload.get("timestamp")
    if timestamp_text:
        update_time = datetime.fromisoformat(timestamp_text.replace("Z", "+00:00"))
        age = abs((datetime.now(timezone.utc) - update_time).total_seconds())
        if age > 300:
            return jsonify({"error": "GPS timestamp is excessively old or in the future."}), 400

    if session.get("role") != "driver":
        return jsonify({"error": "Driver authentication is required."}), 403
    if session.get("assigned_bus_id") != bus_id:
        return jsonify({"error": "You are not authorized to update this bus."}), 403

    try:
        accuracy = float(payload.get("accuracy", 0))
        speed = float(payload.get("speed", 0))
        heading = float(payload.get("heading", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Accuracy, speed and heading must be numeric."}), 400
    if accuracy < 0 or speed < 0 or not 0 <= heading <= 360:
        return jsonify({"error": "Accuracy, speed or heading is outside valid range."}), 400

    database = current_app.extensions["database"]
    route = next((item for item in database.get_routes() if item["BusID"] == bus_id), None)
    if not route:
        return jsonify({"error": "Unknown bus_id."}), 404

    nearest, distance = find_nearest_stop(latitude, longitude, route["Stops"])
    nearest_name = nearest["Name"] if nearest else None
    record = {
        "BusID": bus_id,
        "TimeStamp": payload.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "Latitude": latitude,
        "Longitude": longitude,
        "NearestStop": nearest_name,
        "Speed": speed,
        "Accuracy": accuracy,
        "Heading": heading,
        "Source": "device-gps",
        "TrackingSessionID": session.get("tracking_session_id"),
    }
    database.put_tracking(record)
    arrival = estimate_arrival_minutes(
        distance, float(current_app.config["AVG_BUS_SPEED_KMH"])
    )

    if nearest and distance <= float(current_app.config["PROXIMITY_ALERT_METERS"]):
        cache_key = f"{bus_id}:{nearest_name}"
        now = datetime.now(timezone.utc)
        previous = current_app.extensions["database"]._alert_cache.get(cache_key)
        should_publish = previous is None or (now - previous).total_seconds() >= 300
        if should_publish:
            current_app.extensions["database"]._alert_cache[cache_key] = now
        all_subscriptions = database.get_all_subscriptions() if hasattr(database, "get_all_subscriptions") else database._data["subscriptions"].values()
        for subscription in all_subscriptions:
            if should_publish and subscription["BusID"] == bus_id and subscription["NotificationStatus"] == "Subscribed":
                current_app.extensions["sns"].publish(
                    f"Bus {bus_id} approaching {nearest_name}",
                    f"Bus {bus_id} is within {round(distance)} meters of {nearest_name}.",
                )

    return jsonify({
        "bus_id": bus_id,
        "latitude": latitude,
        "longitude": longitude,
        "nearest_stop": nearest_name,
        "distance_meters": round(distance, 1) if nearest else None,
        "estimated_arrival_minutes": arrival,
        "timestamp": record["TimeStamp"],
    })


@api_bp.route("/buses", methods=["GET"])
def buses():
    routes = current_app.extensions["database"].get_routes()
    latest = current_app.extensions["database"].get_latest_tracking()
    payload = []
    for route in routes:
        location = latest.get(route["BusID"])
        payload.append({
            "bus_id": route["BusID"],
            "bus_number": route["BusNumber"],
            "route_id": route["RouteID"],
            "source": route["Source"],
            "destination": route["Destination"],
            "status": route["Status"],
            "location": location,
            "stops": route["Stops"],
            "source_name": route["Source"],
            "destination_name": route["Destination"],
        })
    return jsonify(payload)


@api_bp.route("/buses/live", methods=["GET"])
def live_buses():
    database = current_app.extensions["database"]
    latest = database.get_latest_tracking()
    routes = database.get_routes()
    payload = []
    for route in routes:
        location = latest.get(route["BusID"])
        if not location or location.get("Source") == "simulation":
            continue
        status = gps_status(location)
        if status != "LIVE GPS":
            continue
        payload.append({
            "bus_id": route["BusID"],
            "bus_number": route["BusNumber"],
            "route_id": route["RouteID"],
            "origin": route["Source"],
            "destination": route["Destination"],
            "location": location,
            "nearest_stop": location.get("NearestStop"),
            "speed": location.get("Speed"),
            "gps_status": status,
            "last_update": location.get("TimeStamp"),
        })
    return jsonify({"count": len(payload), "buses": payload})


@api_bp.route("/bus-search/providers", methods=["GET"])
def bus_search_providers():
    return jsonify({
        "count": 0,
        "providers": [],
        "connected_providers": [],
        "booking_mode": "IN_APP",
        "disclaimer": "Bus search, seats, bookings and payments are completed inside MAGIC BUS.",
    })


def gps_status(location):
    if not location:
        return "GPS Unavailable"
    try:
        timestamp = datetime.fromisoformat(location["TimeStamp"].replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
    except (KeyError, TypeError, ValueError):
        return "GPS Unavailable"
    if age > current_app.config["GPS_FRESHNESS_SECONDS"]:
        return "Live GPS unavailable"
    if location.get("Source") == "simulation":
        return "DEMO MODE"
    return "LIVE GPS"


@api_bp.route("/map/boundaries", methods=["GET"])
def map_boundaries():
    return jsonify({
        "india_states": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/IND/ADM1/geoBoundaries-IND-ADM1_simplified.geojson",
        "india_districts": "https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/IND/ADM2/geoBoundaries-IND-ADM2_simplified.geojson",
        "licenses": {
            "states": "DataMeet India community, CC BY 2.5 IN",
            "districts": "Pathways Data / lgdirectory.gov.in, ODbL 1.0",
        },
        "source": "geoBoundaries",
    })


@api_bp.route("/maps/config", methods=["GET"])
def maps_config():
    browser_key = current_app.config.get("GOOGLE_MAPS_BROWSER_KEY", "")
    return jsonify({
        "provider": "google" if browser_key else "fallback",
        "google_maps_browser_key": browser_key,
        "google_maps_enabled": bool(browser_key),
        "traffic_enabled": bool(browser_key),
    })


@api_bp.route("/places/search", methods=["GET"])
def places_search():
    if not rate_limit(30, 60):
        return jsonify({"error": "Too many place search requests."}), 429
    query = str(request.args.get("q", "")).strip()
    if len(query) < 2:
        return jsonify({"error": "Search query must contain at least two characters."}), 400
    payload, error = google_maps_request("place/textsearch/json", {
        "query": query,
        "region": "in",
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    places = []
    for item in payload.get("results", []):
        geometry = item.get("geometry") or {}
        location = geometry.get("location") or {}
        places.append({
            "place_id": item.get("place_id"),
            "name": item.get("name"),
            "address": item.get("formatted_address"),
            "category": item.get("types", [])[0] if item.get("types") else None,
            "types": item.get("types", []),
            "rating": item.get("rating"),
            "review_count": item.get("user_ratings_total"),
            "open_now": (item.get("opening_hours") or {}).get("open_now"),
            "latitude": location.get("lat"),
            "longitude": location.get("lng"),
            "google_maps_url": f"https://www.google.com/maps/place/?q=place_id:{item.get('place_id')}",
            "source": "Google Maps",
        })
    return jsonify({"count": len(places), "places": places})


@api_bp.route("/places/nearby", methods=["GET"])
def places_nearby():
    if not rate_limit(30, 60):
        return jsonify({"error": "Too many nearby-place requests."}), 429
    try:
        latitude = float(request.args.get("latitude"))
        longitude = float(request.args.get("longitude"))
        radius = min(max(int(request.args.get("radius", "5000")), 500), 50000)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude, longitude and radius are required."}), 400
    place_type = str(request.args.get("type", "")).strip() or "point_of_interest"
    keyword = str(request.args.get("keyword", "")).strip()
    params = {
        "location": f"{latitude},{longitude}",
        "radius": radius,
        "type": place_type,
    }
    if keyword:
        params["keyword"] = keyword
    payload, error = google_maps_request("place/nearbysearch/json", params)
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    places = []
    for item in payload.get("results", []):
        geometry = item.get("geometry") or {}
        location = geometry.get("location") or {}
        places.append({
            "place_id": item.get("place_id"),
            "name": item.get("name"),
            "address": item.get("vicinity"),
            "category": item.get("types", [])[0] if item.get("types") else place_type,
            "types": item.get("types", []),
            "rating": item.get("rating"),
            "review_count": item.get("user_ratings_total"),
            "open_now": (item.get("opening_hours") or {}).get("open_now"),
            "latitude": location.get("lat"),
            "longitude": location.get("lng"),
            "google_maps_url": f"https://www.google.com/maps/place/?q=place_id:{item.get('place_id')}",
            "source": "Google Maps",
        })
    return jsonify({"count": len(places), "places": places})


@api_bp.route("/places/details/<place_id>", methods=["GET"])
def places_details(place_id):
    if not place_id or len(place_id) > 300:
        return jsonify({"error": "A valid place ID is required."}), 400
    fields = "name,formatted_address,geometry,types,rating,user_ratings_total,opening_hours,formatted_phone_number,international_phone_number,website,url,photos"
    payload, error = google_maps_request("place/details/json", {
        "place_id": place_id,
        "fields": fields,
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    item = payload.get("result") or {}
    location = (item.get("geometry") or {}).get("location") or {}
    return jsonify({
        "place_id": place_id,
        "name": item.get("name"),
        "address": item.get("formatted_address"),
        "category": item.get("types", [])[0] if item.get("types") else None,
        "types": item.get("types", []),
        "rating": item.get("rating"),
        "review_count": item.get("user_ratings_total"),
        "opening_hours": item.get("opening_hours"),
        "phone": item.get("formatted_phone_number"),
        "international_phone": item.get("international_phone_number"),
        "website": item.get("website"),
        "google_maps_url": item.get("url"),
        "latitude": location.get("lat"),
        "longitude": location.get("lng"),
        "photo_references": [photo.get("photo_reference") for photo in item.get("photos", []) if photo.get("photo_reference")][:5],
        "source": "Google Maps",
    })


@api_bp.route("/bus-stops/nearby", methods=["GET"])
def bus_stops_nearby():
    if not rate_limit(30, 60):
        return jsonify({"error": "Too many bus-stop requests."}), 429
    try:
        latitude = float(request.args.get("latitude"))
        longitude = float(request.args.get("longitude"))
        radius = min(max(int(request.args.get("radius", "5000")), 500), 10000)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude, longitude and radius are required."}), 400
    keyword = str(request.args.get("keyword", "")).strip()
    combined = []
    seen = set()
    for place_type in ("bus_station", "transit_station"):
        params = {
            "location": f"{latitude},{longitude}",
            "radius": radius,
            "type": place_type,
        }
        if keyword:
            params["keyword"] = keyword
        payload, error = google_maps_request("place/nearbysearch/json", params)
        if error:
            if "not configured" in error:
                return jsonify({"error": error}), 503
            continue
        for item in payload.get("results", []):
            place_id = item.get("place_id")
            if place_id in seen:
                continue
            seen.add(place_id)
            location = (item.get("geometry") or {}).get("location") or {}
            combined.append({
                "place_id": place_id,
                "name": item.get("name"),
                "address": item.get("vicinity"),
                "category": "APSRTC or transit terminal" if "apsrtc" in str(item.get("name", "")).lower() else "Bus stop or transit station",
                "latitude": location.get("lat"),
                "longitude": location.get("lng"),
                "rating": item.get("rating"),
                "google_maps_url": f"https://www.google.com/maps/place/?q=place_id:{place_id}",
                "source": "Google Maps",
            })
    combined.sort(key=lambda place: haversine_meters(
        latitude, longitude, place["latitude"], place["longitude"]
    ) if place["latitude"] is not None and place["longitude"] is not None else float("inf"))
    for place in combined:
        place["distance_meters"] = round(haversine_meters(
            latitude, longitude, place["latitude"], place["longitude"]
        )) if place["latitude"] is not None and place["longitude"] is not None else None
    return jsonify({"count": len(combined), "places": combined})


@api_bp.route("/locations/reverse-geocode", methods=["GET"])
def reverse_geocode():
    try:
        latitude = float(request.args.get("latitude"))
        longitude = float(request.args.get("longitude"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400
    payload, error = google_maps_request("geocode/json", {
        "latlng": f"{latitude},{longitude}",
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    return jsonify({
        "latitude": latitude,
        "longitude": longitude,
        "formatted_address": (payload.get("results") or [{}])[0].get("formatted_address"),
        "results": payload.get("results", [])[:5],
        "source": "Google Maps",
    })


def haversine_meters(lat1, lon1, lat2, lon2):
    from math import radians, sin, cos, atan2, sqrt
    radius = 6371000
    phi1, phi2 = radians(lat1), radians(lat2)
    delta_phi = radians(lat2 - lat1)
    delta_lambda = radians(lon2 - lon1)
    value = sin(delta_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(delta_lambda / 2) ** 2
    return 2 * radius * atan2(sqrt(value), sqrt(1 - value))


@api_bp.route("/routes/directions", methods=["POST"])
def route_directions():
    if not rate_limit(20, 60):
        return jsonify({"error": "Too many routing requests."}), 429
    payload = request.get_json(silent=True) or {}
    origin = str(payload.get("origin", "")).strip()
    destination = str(payload.get("destination", "")).strip()
    mode = str(payload.get("mode", "driving")).strip().lower()
    if not origin or not destination:
        return jsonify({"error": "Origin and destination are required."}), 400
    if mode not in {"driving", "walking", "bicycling", "transit"}:
        return jsonify({"error": "Unsupported travel mode."}), 400
    alternatives = str(payload.get("alternatives", "true")).lower() in {"true", "1", "yes"}
    result, error = google_maps_request("directions/json", {
        "origin": origin,
        "destination": destination,
        "mode": mode,
        "alternatives": "true" if alternatives else "false",
        "departure_time": "now",
        "traffic_model": "best_guess",
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    routes = []
    for route in result.get("routes", []):
        legs = route.get("legs", [])
        routes.append({
            "summary": route.get("summary"),
            "distance_meters": sum(leg.get("distance", {}).get("value", 0) for leg in legs),
            "duration_seconds": sum(leg.get("duration", {}).get("value", 0) for leg in legs),
            "duration_in_traffic_seconds": sum(
                leg.get("duration_in_traffic", leg.get("duration", {})).get("value", 0)
                for leg in legs
            ),
            "start_address": legs[0].get("start_address") if legs else None,
            "end_address": legs[-1].get("end_address") if legs else None,
            "polyline": (route.get("overview_polyline") or {}).get("points"),
            "source": "Google Maps",
        })
    return jsonify({"count": len(routes), "routes": routes})


@api_bp.route("/traffic/route", methods=["GET"])
def traffic_route():
    origin = str(request.args.get("origin", "")).strip()
    destination = str(request.args.get("destination", "")).strip()
    if not origin or not destination:
        return jsonify({"error": "Origin and destination are required."}), 400
    directions, error = google_maps_request("directions/json", {
        "origin": origin,
        "destination": destination,
        "mode": "driving",
        "departure_time": "now",
        "traffic_model": "best_guess",
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    routes = []
    for route in directions.get("routes", []):
        legs = route.get("legs", [])
        routes.append({
            "summary": route.get("summary"),
            "duration_seconds": sum(leg.get("duration", {}).get("value", 0) for leg in legs),
            "duration_in_traffic_seconds": sum(
                leg.get("duration_in_traffic", leg.get("duration", {})).get("value", 0)
                for leg in legs
            ),
        })
    return jsonify({"traffic_status": "AVAILABLE", "routes": routes, "source": "Google Maps"})


def decode_google_polyline(encoded):
    points = []
    index = lat = lng = 0
    while index < len(encoded):
        for is_lng in (False, True):
            result = shift = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        points.append((lat / 100000.0, lng / 100000.0))
    return points


def route_sample_points(polyline, maximum=8):
    if not polyline:
        return []
    points = decode_google_polyline(polyline)
    if len(points) <= maximum:
        return points
    return [points[round(index * (len(points) - 1) / (maximum - 1))] for index in range(maximum)]


@api_bp.route("/places/along-route", methods=["GET"])
def places_along_route():
    if not rate_limit(15, 60):
        return jsonify({"error": "Too many route-place requests."}), 429
    origin = str(request.args.get("origin", "")).strip()
    destination = str(request.args.get("destination", "")).strip()
    radius = min(max(int(request.args.get("radius", "3000")), 500), 10000)
    place_type = str(request.args.get("type", "restaurant")).strip() or "restaurant"
    if not origin or not destination:
        return jsonify({"error": "Origin and destination are required."}), 400
    directions, error = google_maps_request("directions/json", {
        "origin": origin,
        "destination": destination,
        "mode": "driving",
        "alternatives": "false",
    })
    if error:
        return jsonify({"error": error}), 503 if "not configured" in error else 502
    route = (directions.get("routes") or [{}])[0]
    polyline = (route.get("overview_polyline") or {}).get("points")
    route_points = route_sample_points(polyline)
    places = {}
    for latitude, longitude in route_points:
        payload, nearby_error = google_maps_request("place/nearbysearch/json", {
            "location": f"{latitude},{longitude}",
            "radius": radius,
            "type": place_type,
        })
        if nearby_error:
            continue
        for item in payload.get("results", []):
            place_id = item.get("place_id")
            if not place_id or place_id in places:
                continue
            location = (item.get("geometry") or {}).get("location") or {}
            places[place_id] = {
                "place_id": place_id,
                "name": item.get("name"),
                "address": item.get("vicinity"),
                "category": place_type,
                "latitude": location.get("lat"),
                "longitude": location.get("lng"),
                "rating": item.get("rating"),
                "review_count": item.get("user_ratings_total"),
                "open_now": (item.get("opening_hours") or {}).get("open_now"),
                "google_maps_url": f"https://www.google.com/maps/place/?q=place_id:{place_id}",
                "source": "Google Maps",
            }
    return jsonify({
        "count": len(places),
        "route_radius_meters": radius,
        "places": list(places.values()),
        "disclaimer": "Route proximity does not mean the bus operator stops at a place.",
    })


@api_bp.route("/map/search", methods=["GET"])
def map_search():
    query = str(request.args.get("q", "")).strip()
    if len(query) < 2:
        return jsonify({"error": "Search query must contain at least two characters."}), 400
    params = urlencode({
        "format": "jsonv2",
        "q": query,
        "countrycodes": "in",
        "limit": 8,
        "addressdetails": 1,
    })
    request_obj = Request(
        f"https://nominatim.openstreetmap.org/search?{params}",
        headers={"User-Agent": "MAGIC-BUS/1.0 (development mapping application)", "Accept": "application/json"},
    )
    try:
        with urlopen(request_obj, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        return jsonify({"error": "Location search is temporarily unavailable.", "detail": str(error)}), 502
    return jsonify([{
        "name": item.get("display_name"),
        "category": item.get("type"),
        "latitude": float(item["lat"]),
        "longitude": float(item["lon"]),
        "source": "OpenStreetMap Nominatim",
    } for item in payload])


_OVERPASS_TAGS = {
    "transport": ["amenity=bus_station", "highway=bus_stop", "railway=station", "aeroway=aerodrome", "amenity=taxi", "amenity=ferry_terminal"],
    "food": ["amenity=restaurant", "amenity=cafe", "amenity=fast_food", "amenity=food_court", "shop=bakery"],
    "facilities": ["amenity=hospital", "amenity=pharmacy", "amenity=school", "amenity=college", "amenity=university", "amenity=police", "amenity=fire_station", "office=government"],
    "other": ["shop=mall", "shop=supermarket", "tourism=attraction", "leisure=park", "amenity=atm", "amenity=fuel", "amenity=parking", "natural=beach"],
}


@api_bp.route("/map/poi", methods=["POST"])
def map_poi():
    payload = request.get_json(silent=True) or {}
    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
        radius = min(max(int(payload.get("radius", 5000)), 250), 25000)
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid latitude, longitude and radius are required."}), 400
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return jsonify({"error": "Latitude or longitude is outside valid geographic limits."}), 400
    categories = payload.get("categories") or ["transport"]
    if isinstance(categories, str):
        categories = [categories]
    tag_filters = []
    for category in categories:
        tag_filters.extend(_OVERPASS_TAGS.get(category, []))
    if not tag_filters:
        return jsonify({"error": "No supported POI category was requested."}), 400
    clauses = []
    for tag in tag_filters:
        key, value = tag.split("=", 1)
        clauses.append(f'nwr["{key}"="{value}"](around:{radius},{latitude},{longitude});')
    overpass_query = "[out:json][timeout:25];(" + "".join(clauses) + ");out center 100;"
    request_obj = Request(
        "https://overpass-api.de/api/interpreter",
        data=overpass_query.encode("utf-8"),
        headers={"User-Agent": "MAGIC-BUS/1.0 (development mapping application)", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(request_obj, timeout=30) as response:
            overpass = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        return jsonify({"error": "Points of interest are temporarily unavailable.", "detail": str(error)}), 502
    places = []
    for element in overpass.get("elements", []):
        tags = element.get("tags") or {}
        latitude_value = element.get("lat")
        longitude_value = element.get("lon")
        if latitude_value is None or longitude_value is None:
            center = element.get("center") or {}
            latitude_value = center.get("lat")
            longitude_value = center.get("lon")
        if latitude_value is None or longitude_value is None:
            continue
        category = "other"
        for category_name, filters in _OVERPASS_TAGS.items():
            if any(tags.get(filter_name.split("=", 1)[0]) == filter_name.split("=", 1)[1] for filter_name in filters):
                category = category_name
                break
        address_parts = [tags.get("addr:housename"), tags.get("addr:housenumber"), tags.get("addr:street"),
                         tags.get("addr:suburb"), tags.get("addr:city"), tags.get("addr:postcode")]
        address = ", ".join(str(part) for part in address_parts if part)
        places.append({
            "osm_id": element.get("id"),
            "name": tags.get("name") or tags.get("operator") or tags.get("brand") or "Unnamed location",
            "category": category,
            "type": tags.get("amenity") or tags.get("railway") or tags.get("aeroway") or tags.get("shop") or tags.get("tourism") or tags.get("leisure") or tags.get("natural") or "point_of_interest",
            "address": address or None,
            "latitude": float(latitude_value),
            "longitude": float(longitude_value),
            "source": "OpenStreetMap",
        })
    return jsonify({"count": len(places), "places": places})


@api_bp.route("/map/andhra-districts", methods=["GET"])
def andhra_districts():
    districts = [
        "Alluri Sitharama Raju", "Anakapalli", "Anantapur", "Annamayya", "Bapatla",
        "Chittoor", "East Godavari", "Eluru", "Guntur", "Kakinada", "Konaseema",
        "Krishna", "Kurnool", "Nandyal", "Nellore", "NTR", "Palnadu", "Prakasam",
        "Sri Sathya Sai", "Srikakulam", "Tirupati", "Visakhapatnam", "Vizianagaram",
        "West Godavari", "YSR Kadapa", "Parvathipuram Manyam",
    ]
    return jsonify({
        "state": "Andhra Pradesh",
        "districts": districts,
        "count": len(districts),
        "boundary_source": "/api/v1/map/boundaries",
        "note": "District boundaries are provided by the licensed geoBoundaries dataset.",
    })


@api_bp.route("/apsrtc/services", methods=["GET"])
def apsrtc_services():
    from services.apsrtc_provider import AuthorizedFeedProvider, DemoProvider
    provider = AuthorizedFeedProvider() if os.getenv("APSRTC_AUTHORIZED_FEED_URL") else DemoProvider()
    try:
        services = provider.search_services(
            request.args.get("from", ""),
            request.args.get("to", ""),
            request.args.get("date"),
            request.args.get("departure_time"),
            request.args.get("service_type"),
        )
    except Exception as error:
        return jsonify({
            "error": "Authorized APSRTC service feed is temporarily unavailable.",
            "detail": str(error),
        }), 502
    return jsonify({
        "count": len(services),
        "services": services,
        "integration_status": "AUTHORIZED FEED CONNECTED" if os.getenv("APSRTC_AUTHORIZED_FEED_URL") else "NOT CONFIGURED",
        "live_tracking_claim": "Only locations returned by the authorized feed are live.",
    })


@api_bp.route("/apsrtc/services/<bus_id>", methods=["GET"])
def apsrtc_service(bus_id):
    from services.apsrtc_provider import AuthorizedFeedProvider, DemoProvider
    provider = AuthorizedFeedProvider() if os.getenv("APSRTC_AUTHORIZED_FEED_URL") else DemoProvider()
    service = provider.get_service(bus_id)
    if not service:
        return jsonify({"error": "No verified APSRTC service is available.", "integration_status":
                        "AUTHORIZED FEED CONNECTED" if os.getenv("APSRTC_AUTHORIZED_FEED_URL") else "NOT CONFIGURED"}), 404
    return jsonify(service)


@api_bp.route("/locations", methods=["GET"])
def locations():
    latest = current_app.extensions["database"].get_latest_tracking()
    routes = {route["BusID"]: route for route in current_app.extensions["database"].get_routes()}
    payload = []
    for bus_id, location in latest.items():
        payload.append({"bus_id": bus_id, "location": location, "gps_status": gps_status(location),
                        "route": routes.get(bus_id)})
    return jsonify(payload)


@api_bp.route("/locations/<bus_id>", methods=["GET"])
def location(bus_id):
    bus_id = bus_id.upper()
    location = current_app.extensions["database"].get_latest_tracking(bus_id)
    route = current_app.extensions["database"].get_route(bus_id)
    if not route:
        return jsonify({"error": "Unknown bus_id."}), 404
    return jsonify({"bus_id": bus_id, "location": location, "gps_status": gps_status(location),
                    "route": route})


@api_bp.route("/routes", methods=["GET"])
def routes_api():
    return jsonify(current_app.extensions["database"].get_routes())


@api_bp.route("/routes/<route_id>", methods=["GET"])
def route_api(route_id):
    route = next((item for item in current_app.extensions["database"].get_routes()
                  if item["RouteID"].lower() == route_id.lower()), None)
    if not route:
        return jsonify({"error": "Unknown route_id."}), 404
    return jsonify(route)


@api_bp.route("/cities", methods=["GET"])
def cities():
    return jsonify(getattr(current_app.extensions["database"], "cities", [
        {"Name": "Kadapa", "Latitude": 14.4752936, "Longitude": 78.8216861},
        {"Name": "Tirupati", "Latitude": 13.6316368, "Longitude": 79.4231711},
        {"Name": "Kurnool", "Latitude": 15.8309251, "Longitude": 78.0425373},
        {"Name": "Nellore", "Latitude": 14.4493717, "Longitude": 79.9873763},
        {"Name": "Guntur", "Latitude": 16.2915189, "Longitude": 80.4541588},
    ]))


@api_bp.route("/buses/search", methods=["GET"])
def search_buses():
    source = request.args.get("from", "").strip().lower()
    destination = request.args.get("to", "").strip().lower()
    service_type = request.args.get("service_type", "").strip()
    if service_type and service_type not in SERVICE_TYPES:
        return jsonify({"error": "Invalid service type.", "valid_service_types": list(SERVICE_TYPES)}), 400
    service_type_lower = service_type.lower()
    database = current_app.extensions["database"]
    results = []
    for route in database.get_routes():
        if source and source not in route["Source"].lower():
            continue
        if destination and destination not in route["Destination"].lower():
            continue
        if service_type and service_type != "All Bus Types":
            route_types = {
                str(route.get("ServiceType") or "").lower(),
                str(route.get("ServiceCategory") or "").lower(),
            }
            if service_type_lower not in route_types:
                continue
        seats = database.get_seats(route["BusID"])
        available_seats = sum(seat["Status"] == "available" for seat in seats)
        results.append({
            "bus_id": route["BusID"],
            "bus_number": route["BusNumber"],
            "operator": route["Operator"],
            "service_category": route["ServiceCategory"],
            "origin": route["Source"],
            "destination": route["Destination"],
            "departure_time": route["DepartureTime"],
            "arrival_time": route["ArrivalTime"],
            "gps_availability": route["GPSAvailability"],
            "data_type": route["DataType"],
            "service_type": route.get("ServiceType") or route.get("ServiceCategory") or "Ordinary",
            "available_seats": available_seats,
            "demo_fare": 500,
        })
    return jsonify({"count": len(results), "results": results})


@api_bp.route("/stops", methods=["GET"])
def stops():
    route_id = request.args.get("route_id")
    routes = current_app.extensions["database"].get_routes()
    if route_id:
        routes = [route for route in routes if route["RouteID"].lower() == route_id.lower()]
    payload = []
    for route in routes:
        payload.extend({"route_id": route["RouteID"], "bus_id": route["BusID"], **stop}
                       for stop in route["Stops"])
    return jsonify(payload)


@api_bp.route("/stops", methods=["POST"])
def add_stop_api():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin authentication is required."}), 403
    payload = request.get_json(silent=True) or {}
    bus_id = str(payload.get("bus_id", "")).strip().upper()
    route = current_app.extensions["database"].get_route(bus_id)
    if not route:
        return jsonify({"error": "Unknown bus_id."}), 404
    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
        sequence = int(payload.get("sequence") or len(route.get("Stops", [])) + 1)
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid latitude, longitude and sequence are required."}), 400
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return jsonify({"error": "Latitude or longitude is outside valid geographic limits."}), 400
    name = str(payload.get("name", "")).strip()
    city = str(payload.get("city", "")).strip()
    if not name or not city:
        return jsonify({"error": "Stop name and city are required."}), 400
    stop = {
        "StopID": str(payload.get("stop_id", "")).strip() or str(uuid.uuid4()),
        "Name": name,
        "City": city,
        "Address": str(payload.get("address", "")).strip(),
        "Latitude": latitude,
        "Longitude": longitude,
        "Sequence": sequence,
        "ExpectedArrival": payload.get("expected_arrival"),
        "ExpectedDeparture": payload.get("expected_departure"),
        "Boarding": bool(payload.get("boarding", True)),
        "Dropping": bool(payload.get("dropping", True)),
    }
    saved = current_app.extensions["database"].put_stop(bus_id, stop)
    return jsonify(saved), 201


@api_bp.route("/stops/<bus_id>/<stop_id>", methods=["DELETE"])
def remove_stop_api(bus_id, stop_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin authentication is required."}), 403
    removed = current_app.extensions["database"].remove_stop(bus_id.upper(), stop_id)
    if not removed:
        return jsonify({"error": "Unknown bus or stop."}), 404
    return jsonify({"status": "removed", "bus_id": bus_id.upper(), "stop_id": stop_id})


@api_bp.route("/buses/<bus_id>/eta", methods=["GET"])
def eta(bus_id):
    bus_id = bus_id.upper()
    route = current_app.extensions["database"].get_route(bus_id)
    location = current_app.extensions["database"].get_latest_tracking(bus_id)
    if not route:
        return jsonify({"error": "Unknown bus_id."}), 404
    if not location:
        return jsonify({"error": "No GPS location is available.", "gps_status": "GPS Unavailable"}), 404
    nearest, distance = find_nearest_stop(location["Latitude"], location["Longitude"], route["Stops"])
    speed = location.get("Speed")
    arrival = estimate_arrival_minutes(distance, float(speed or current_app.config["AVG_BUS_SPEED_KMH"]))
    return jsonify({
        "bus_id": bus_id,
        "nearest_stop": nearest["Name"] if nearest else None,
        "distance_meters": round(distance, 1) if nearest else None,
        "estimated_arrival_minutes": arrival,
        "gps_status": gps_status(location),
        "eta_is_approximate": True,
    })


@api_bp.route("/driver/start", methods=["POST"])
def driver_start():
    if session.get("role") != "driver":
        return jsonify({"error": "Driver authentication is required."}), 403
    payload = request.get_json(silent=True) or {}
    bus_id = str(payload.get("bus_id", "")).upper()
    if bus_id != session.get("assigned_bus_id"):
        return jsonify({"error": "You are not authorized to start this bus tracking."}), 403
    record = current_app.extensions["database"].start_tracking_session(bus_id, session["user_id"])
    session["tracking_session_id"] = record["TrackingSessionID"]
    return jsonify(record), 201


@api_bp.route("/driver/stop", methods=["POST"])
def driver_stop():
    if session.get("role") != "driver":
        return jsonify({"error": "Driver authentication is required."}), 403
    payload = request.get_json(silent=True) or {}
    session_id = payload.get("session_id") or session.get("tracking_session_id")
    record = current_app.extensions["database"].stop_tracking_session(session_id)
    if not record:
        return jsonify({"error": "Tracking session not found."}), 404
    session.pop("tracking_session_id", None)
    return jsonify(record)


@api_bp.route("/subscriptions", methods=["POST"])
def subscriptions():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    payload = request.get_json(silent=True) or {}
    bus_id = str(payload.get("bus_id", "")).upper()
    stop_name = str(payload.get("stop_name", "")).strip()
    route = current_app.extensions["database"].get_route(bus_id)
    if not route:
        return jsonify({"error": "Unknown bus_id."}), 404
    record = {
        "SubscriptionID": f"{session['user_id']}:{bus_id}:{stop_name}",
        "UserID": session["user_id"],
        "BusID": bus_id,
        "StopName": stop_name,
        "Email": session["email"],
        "NotificationStatus": "Subscribed",
    }
    current_app.extensions["database"].put_subscription(record)
    return jsonify(record), 201


@api_bp.route("/travel-history", methods=["GET"])
@api_bp.route("/notifications", methods=["GET"])
def passenger_data():
    if "user_id" not in session:
        return jsonify({"error": "Authentication is required."}), 401
    if request.path.endswith("/travel-history"):
        return jsonify(current_app.extensions["database"].get_history(session["user_id"]))
    return jsonify([])
