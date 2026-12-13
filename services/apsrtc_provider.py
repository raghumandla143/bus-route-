from abc import ABC, abstractmethod
import json
import os
from urllib.request import Request, urlopen


class APSRTCProvider(ABC):
    @abstractmethod
    def search_services(self, source, destination, travel_date=None, departure_time=None, service_type=None):
        """Return only authorized, verified APSRTC timetable or feed records."""
        raise NotImplementedError

    @abstractmethod
    def get_service(self, bus_id):
        raise NotImplementedError

    @abstractmethod
    def get_live_location(self, bus_id):
        raise NotImplementedError


class DemoProvider(APSRTCProvider):
    """No official feed: returns no claims of real service or GPS availability."""

    def search_services(self, source, destination, travel_date=None, departure_time=None, service_type=None):
        return []

    def get_service(self, bus_id):
        return None

    def get_live_location(self, bus_id):
        return None


class AuthorizedFeedProvider(APSRTCProvider):
    """Adapter for an authorized APSRTC or operator JSON feed; never scrapes APSRTC web pages."""

    def __init__(self, feed_url=None):
        self.feed_url = feed_url or os.getenv("APSRTC_AUTHORIZED_FEED_URL", "")

    def _fetch(self):
        if not self.feed_url:
            return []
        request = Request(
            self.feed_url,
            headers={"Accept": "application/json", "User-Agent": "MAGIC-BUS/1.0"},
        )
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict):
            return payload.get("services") or payload.get("routes") or []
        if isinstance(payload, list):
            return payload
        return []

    def search_services(self, source, destination, travel_date=None, departure_time=None, service_type=None):
        source_name = (source or "").lower()
        destination_name = (destination or "").lower()
        results = []
        for service in self._fetch():
            if source_name and source_name not in str(service.get("source") or service.get("Source") or "").lower():
                continue
            if destination_name and destination_name not in str(service.get("destination") or service.get("Destination") or "").lower():
                continue
            if service_type and service_type.lower() not in str(service.get("service_category") or service.get("ServiceCategory") or "").lower():
                continue
            results.append(service)
        return results

    def get_service(self, bus_id):
        for service in self._fetch():
            if str(service.get("bus_id") or service.get("BusID") or "").upper() == bus_id.upper():
                return service
        return None

    def get_live_location(self, bus_id):
        service = self.get_service(bus_id)
        if not service:
            return None
        location = service.get("live_location") or service.get("LiveLocation")
        if not isinstance(location, dict):
            return None
        return location
