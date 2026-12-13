import pytest
import tempfile
from datetime import datetime, timezone

from app import create_app
from services.tracking_service import haversine_meters, validate_gps


@pytest.fixture
def client():
    temp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    temp.close()
    class TestConfig:
        SECRET_KEY = "test-secret"
        ENABLE_AWS = False
        AWS_REGION = "ap-south-1"
        DYNAMODB_ENDPOINT = ""
        SNS_TOPIC_ARN = ""
        DATABASE_MODE = "sqlite"
        SQLITE_PATH = temp.name
        SESSION_COOKIE_HTTPONLY = True
        SESSION_COOKIE_SAMESITE = "Lax"
        SESSION_COOKIE_SECURE = False
        PERMANENT_SESSION_LIFETIME = __import__("datetime").timedelta(days=1)
        AVG_BUS_SPEED_KMH = 25
        PROXIMITY_ALERT_METERS = 500
        GPS_FRESHNESS_SECONDS = 45
    app = create_app(TestConfig)
    app.config.update(TESTING=True)
    return app.test_client()


def test_haversine_and_gps_validation():
    assert haversine_meters(14.4673, 78.8242, 14.4673, 78.8242) == 0
    lat, lon = validate_gps("14.4673", "78.8242", "2026-12-12T10:30:00Z")
    assert lat == 14.4673 and lon == 78.8242


def test_invalid_gps_coordinates():
    with pytest.raises(ValueError):
        validate_gps(91, 78)


def test_track_api_requires_driver_session(client):
    timestamp = datetime.now(timezone.utc).isoformat()
    response = client.post("/api/v1/track", json={
        "bus_id": "BUS101",
        "latitude": 14.4673,
        "longitude": 78.8242,
        "accuracy": 10,
        "speed": 20,
        "heading": 90,
        "timestamp": timestamp,
    })
    assert response.status_code == 403


def test_track_api_accepts_valid_data_and_rejects_unknown_bus(client):
    timestamp = datetime.now(timezone.utc).isoformat()
    with client.session_transaction() as session:
        session["role"] = "driver"
        session["assigned_bus_id"] = "BUS101"
    valid = client.post("/api/v1/track", json={
        "bus_id": "BUS101",
        "latitude": 14.4673,
        "longitude": 78.8242,
        "timestamp": timestamp,
    })
    assert valid.status_code == 200
    assert valid.json["nearest_stop"] == "Kadapa"

    invalid = client.post("/api/v1/track", json={
        "bus_id": "BUS101",
        "latitude": 91,
        "longitude": 78,
        "timestamp": timestamp,
    })
    assert invalid.status_code == 400

    unauthorized = client.post("/api/v1/track", json={
        "bus_id": "BUS204",
        "latitude": 14.4520,
        "longitude": 78.8140,
        "accuracy": 10,
        "speed": 20,
        "heading": 90,
        "timestamp": timestamp,
    })
    assert unauthorized.status_code == 403


def test_seat_lock_booking_and_sandbox_payment(client):
    with client.session_transaction() as session:
        session["user_id"] = "passenger-1"
        session["full_name"] = "Test Passenger"
        session["email"] = "passenger@example.com"
        session["phone"] = "9876543210"
        session["role"] = "passenger"

    locked = client.post("/api/v1/seats/lock", json={
        "trip_id": "BUS101",
        "seat_numbers": ["19", "20"],
    })
    assert locked.status_code == 201

    booked = client.post("/api/v1/bookings", json={
        "trip_id": "BUS101",
        "seat_numbers": ["19", "20"],
        "passengers": [{"Name": "Test Passenger", "Age": 30}],
    })
    assert booked.status_code == 201
    booking = booked.json

    payment = client.post("/api/v1/payments/create", json={
        "booking_id": booking["BookingID"],
    })
    assert payment.status_code == 201

    verified = client.post("/api/v1/payments/verify", json={
        "booking_id": booking["BookingID"],
        "payment_id": payment.json["PaymentID"],
        "sandbox": True,
    })
    assert verified.status_code == 200
    assert verified.json["booking"]["Status"] == "CONFIRMED"

    payments = client.get("/api/v1/users/me/payments")
    assert payments.status_code == 200
    assert len(payments.json) == 1
    assert payments.json[0]["Status"] == "VERIFIED"
