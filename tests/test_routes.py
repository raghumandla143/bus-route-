import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
    with client_session(app) as test_client:
        yield test_client


from contextlib import contextmanager

@contextmanager
def client_session(app):
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session["user_id"] = "test-user"
        session["full_name"] = "Test Passenger"
        session["email"] = "test@example.com"
        session["phone"] = "9876543210"
    yield test_client


def test_bus_routes_and_search(client):
    response = client.get("/routes")
    assert response.status_code == 200
    assert b"Kadapa" in response.data

    search = client.get("/routes?source=kadapa&destination=kurnool")
    assert b"BUS204" not in search.data
    assert b"Kurnool" in search.data


def test_public_service_type_search_without_session():
    app = create_app()
    app.config.update(TESTING=True)
    with app.test_client() as public_client:
        response = public_client.get("/search?from=Kadapa&to=Tirupati&service_type=Express")
        assert response.status_code == 200
        assert b"DEMO-101" in response.data


def test_service_type_search_filter_and_validation(client):
    express = client.get("/search?from=Kadapa&to=Tirupati&service_type=Express")
    assert express.status_code == 200
    assert b"DEMO-101" in express.data
    assert b"DEMO-204" not in express.data

    all_types = client.get("/search?from=Kadapa&service_type=All%20Bus%20Types")
    assert all_types.status_code == 200
    assert b"DEMO-101" in all_types.data
    assert b"DEMO-204" in all_types.data

    invalid = client.get("/api/v1/buses/search?service_type=Unknown")
    assert invalid.status_code == 400
    assert "valid_service_types" in invalid.json

    filtered = client.get("/api/v1/buses/search?from=Kadapa&service_type=Express")
    assert filtered.status_code == 200
    assert filtered.json["count"] == 1
    assert filtered.json["results"][0]["available_seats"] <= 20


def test_real_city_coverage_and_multi_stop_route(client):
    cities = client.get("/api/v1/cities")
    assert cities.status_code == 200
    names = {city["Name"] for city in cities.json}
    assert {"Visakhapatnam", "Vijayawada", "Tirupati", "Srikakulam"} <= names

    route = client.get("/api/v1/routes/R-VSP-VJA-GNT-NLR-TPTY")
    assert route.status_code == 200
    assert len(route.json["Stops"]) >= 5


def test_admin_can_add_and_remove_stop_through_api(client):
    with client.session_transaction() as session:
        session["role"] = "admin"
    response = client.post("/api/v1/stops", json={
        "bus_id": "BUS408",
        "name": "Guntur Junction",
        "city": "Guntur",
        "address": "Guntur Junction, Station Road",
        "latitude": 16.3010828,
        "longitude": 80.4431321,
        "sequence": 6,
        "boarding": True,
        "dropping": True,
    })
    assert response.status_code == 201
    stop_id = response.json["StopID"]
    removed = client.delete(f"/api/v1/stops/BUS408/{stop_id}")
    assert removed.status_code == 200


def test_india_map_boundaries_and_ap_district_listing(client):
    boundaries = client.get("/api/v1/map/boundaries")
    assert boundaries.status_code == 200
    assert "india_states" in boundaries.json
    assert "india_districts" in boundaries.json

    districts = client.get("/api/v1/map/andhra-districts")
    assert districts.status_code == 200
    assert districts.json["count"] == 26
    assert "Visakhapatnam" in districts.json["districts"]


def test_map_search_requires_query_and_apsrtc_is_not_claimed_unconfigured(client):
    invalid = client.get("/api/v1/map/search?q=")
    assert invalid.status_code == 400

    apsrtc = client.get("/api/v1/apsrtc/services")
    assert apsrtc.status_code == 200
    assert apsrtc.json["integration_status"] == "NOT CONFIGURED"
    assert apsrtc.json["count"] == 0


def test_google_maps_config_and_place_endpoints_are_key_safe(client):
    config = client.get("/api/v1/maps/config")
    assert config.status_code == 200
    assert "google_maps_browser_key" in config.json
    assert isinstance(config.json["google_maps_browser_key"], str)

    search = client.get("/api/v1/places/search?q=RTC%20Complex")
    assert search.status_code in {502, 503}

    nearby = client.get(
        "/api/v1/places/nearby?latitude=17.6868&longitude=83.2185&radius=5000&type=bus_station"
    )
    assert nearby.status_code in {502, 503}

    details = client.get("/api/v1/places/details/test-place-id")
    assert details.status_code in {502, 503}


def test_premium_homepage_and_live_bus_endpoint(client):
    homepage = client.get("/")
    assert homepage.status_code == 200
    assert b"Book Your Bus" in homepage.data
    assert b"Track Your Bus in Real Time" in homepage.data
    assert b"APSRTC Services" in homepage.data
    assert b"Explore Live Map" in homepage.data

    live = client.get("/api/v1/buses/live")
    assert live.status_code == 200
    assert "count" in live.json
    assert "buses" in live.json
    assert all(bus["gps_status"] == "LIVE GPS" for bus in live.json["buses"])


def test_magic_bus_brand_partner_links_and_search_history(client):
    homepage = client.get("/")
    assert homepage.status_code == 200
    assert b"MAGIC BUS" in homepage.data
    assert b"APNA BUS LIVE" not in homepage.data

    providers = client.get("/api/v1/bus-search/providers?from=Visakhapatnam&to=Vijayawada")
    assert providers.status_code == 200
    assert providers.json["count"] == 0
    assert providers.json["connected_providers"] == []
    assert providers.json["booking_mode"] == "IN_APP"

    with client.session_transaction() as session:
        session["user_id"] = "history-test-user"
        session["role"] = "passenger"
    client.get("/search?from=Visakhapatnam&to=Vijayawada&journey_date=2026-12-20&passengers=2")
    history = client.get("/history", follow_redirects=True)
    assert history.status_code == 200
    assert b"Visakhapatnam" in history.data
