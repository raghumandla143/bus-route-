import pytest
import tempfile

from app import create_app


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


def test_registration_duplicate_login_and_logout(client):
    response = client.post("/register", data={
        "full_name": "Test Passenger",
        "email": "passenger@example.com",
        "phone": "9876543210",
        "password": "Secure123!",
        "confirm_password": "Secure123!",
    })
    assert response.status_code == 302

    duplicate = client.post("/register", data={
        "full_name": "Another Person",
        "email": "passenger@example.com",
        "phone": "9876543211",
        "password": "Secure123!",
        "confirm_password": "Secure123!",
    })
    assert b"already exists" in duplicate.data

    login = client.post("/login", data={
        "email": "passenger@example.com",
        "password": "Secure123!",
    }, follow_redirects=True)
    assert b"Dashboard" in login.data

    logout = client.get("/logout", follow_redirects=True)
    assert b"logged out securely" in logout.data


def test_dashboard_requires_login(client):
    response = client.get("/dashboard", follow_redirects=True)
    assert b"Please log in" in response.data
