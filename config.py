import os
from datetime import timedelta


SERVICE_TYPES = (
    "All Bus Types",
    "Ordinary",
    "Express",
    "Deluxe",
    "Super Luxury",
    "AC Bus",
    "Non-AC Bus",
    "Sleeper",
    "Volvo",
    "Electric Bus",
)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
    SNS_TOPIC_ARN = os.getenv("SNS_TOPIC_ARN", "")
    ENABLE_AWS = os.getenv("ENABLE_AWS", "false").lower() == "true"
    DYNAMODB_ENDPOINT = os.getenv("DYNAMODB_ENDPOINT_URL", "")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(days=int(os.getenv("SESSION_DAYS", "7")))
    AVG_BUS_SPEED_KMH = float(os.getenv("AVG_BUS_SPEED_KMH", "25"))
    PROXIMITY_ALERT_METERS = float(os.getenv("PROXIMITY_ALERT_METERS", "500"))
    GPS_FRESHNESS_SECONDS = int(os.getenv("GPS_FRESHNESS_SECONDS", "45"))
    DATABASE_MODE = os.getenv("DATABASE_MODE", "sqlite" if not os.getenv("ENABLE_AWS", "").lower() == "true" else "dynamodb")
    SQLITE_PATH = os.getenv("SQLITE_PATH", "citybus.db")
    GOOGLE_MAPS_SERVER_KEY = os.getenv("GOOGLE_MAPS_SERVER_KEY", "")
    GOOGLE_MAPS_BROWSER_KEY = os.getenv("GOOGLE_MAPS_BROWSER_KEY", "")
