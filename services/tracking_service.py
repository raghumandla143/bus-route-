import math
from datetime import datetime, timezone


def haversine_meters(lat1, lon1, lat2, lon2):
    earth_radius = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return earth_radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def validate_gps(latitude, longitude, timestamp=None):
    try:
        lat, lon = float(latitude), float(longitude)
    except (TypeError, ValueError):
        raise ValueError("Latitude and longitude must be numeric.")
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("Latitude or longitude is outside valid range.")
    if timestamp:
        try:
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            raise ValueError("Timestamp must be a valid ISO 8601 value.")
    return lat, lon


def find_nearest_stop(latitude, longitude, stops):
    nearest = None
    nearest_distance = float("inf")
    for stop in stops:
        if "Latitude" not in stop or "Longitude" not in stop:
            continue
        distance = haversine_meters(latitude, longitude, float(stop["Latitude"]), float(stop["Longitude"]))
        if distance < nearest_distance:
            nearest = stop
            nearest_distance = distance
    return nearest, nearest_distance


def estimate_arrival_minutes(distance_meters, average_speed_kmh):
    if distance_meters == float("inf") or average_speed_kmh <= 0:
        return None
    return max(1, round(distance_meters / 1000 / average_speed_kmh * 60))
