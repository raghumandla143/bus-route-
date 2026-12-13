import os
import secrets
from flask import Flask, render_template, request, session, abort

from config import Config
from routes.auth import auth_bp
from routes.dashboard import dashboard_bp
from routes.buses import buses_bp
from routes.api import api_bp
from services.dynamodb_service import DynamoDBService
from services.sns_service import SNSService
from services.sqlite_service import SQLiteRepository


def seed_demo_data(database):
    database.cities = [
        {"CityID": "kadapa", "Name": "Kadapa", "Latitude": 14.4752936, "Longitude": 78.8216861,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "tirupati", "Name": "Tirupati", "Latitude": 13.6316368, "Longitude": 79.4231711,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "kurnool", "Name": "Kurnool", "Latitude": 15.8309251, "Longitude": 78.0425373,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "nellore", "Name": "Nellore", "Latitude": 14.4493717, "Longitude": 79.9873763,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "guntur", "Name": "Guntur", "Latitude": 16.2915189, "Longitude": 80.4541588,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "rajampet", "Name": "Rajampet", "Latitude": 14.1947845, "Longitude": 79.1629232,
         "Source": "OpenStreetMap Nominatim road-place result; verify before production use", "State": "Andhra Pradesh"},
        {"CityID": "visakhapatnam", "Name": "Visakhapatnam", "Latitude": 17.6868159, "Longitude": 83.2184815,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "vijayawada", "Name": "Vijayawada", "Latitude": 16.5193, "Longitude": 80.6307,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "anantapur", "Name": "Anantapur", "Latitude": 14.6819, "Longitude": 77.6006,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
        {"CityID": "srikakulam", "Name": "Srikakulam", "Latitude": 18.2949, "Longitude": 83.8938,
         "Source": "OpenStreetMap Nominatim", "State": "Andhra Pradesh"},
    ]
    routes = [
        {"BusID": "BUS101", "BusNumber": "DEMO-101", "RouteID": "R-KDP-TPTY",
         "Operator": "Demonstration Only", "ServiceCategory": "Express", "ServiceType": "Express",
         "Source": "Kadapa", "Destination": "Tirupati", "Distance": "Road distance requires OSRM",
         "Status": "Active", "GPSAvailability": "Demonstration Bus",
         "DepartureTime": None, "ArrivalTime": None, "DataType": "DEMO",
         "RouteGeoJSON": None,
         "Stops": [
             {"Name": "Kadapa", "Latitude": 14.4752936, "Longitude": 78.8216861},
             {"Name": "Tirupati", "Latitude": 13.6316368, "Longitude": 79.4231711},
         ]},
        {"BusID": "BUS204", "BusNumber": "DEMO-204", "RouteID": "R-KDP-KNL",
         "Operator": "Demonstration Only", "ServiceCategory": "Super Luxury", "ServiceType": "Super Luxury",
         "Source": "Kadapa", "Destination": "Kurnool", "Distance": "Road distance requires OSRM",
         "Status": "Active", "GPSAvailability": "Scheduled Service",
         "DepartureTime": None, "ArrivalTime": None, "DataType": "DEMO",
         "RouteGeoJSON": None,
         "Stops": [
             {"Name": "Kadapa", "Latitude": 14.4752936, "Longitude": 78.8216861},
             {"Name": "Kurnool", "Latitude": 15.8309251, "Longitude": 78.0425373},
         ]},
        {"BusID": "BUS307", "BusNumber": "DEMO-307", "RouteID": "R-NLR-GNT",
         "Operator": "Demonstration Only", "ServiceCategory": "Deluxe", "ServiceType": "Deluxe",
         "Source": "Nellore", "Destination": "Guntur", "Distance": "Road distance requires OSRM",
         "Status": "Maintenance", "GPSAvailability": "GPS Unavailable",
         "DepartureTime": None, "ArrivalTime": None, "DataType": "DEMO",
         "RouteGeoJSON": None,
         "Stops": [
             {"Name": "Nellore", "Latitude": 14.4493717, "Longitude": 79.9873763},
             {"Name": "Guntur", "Latitude": 16.2915189, "Longitude": 80.4541588},
         ]},
        {"BusID": "BUS408", "BusNumber": "DEMO-408", "RouteID": "R-VSP-VJA-GNT-NLR-TPTY",
         "Operator": "Demonstration Only", "ServiceCategory": "AC Bus", "ServiceType": "AC Bus",
         "Source": "Visakhapatnam", "Destination": "Tirupati", "Distance": "Road distance requires OSRM",
         "Status": "Active", "GPSAvailability": "Demonstration Bus",
         "DepartureTime": None, "ArrivalTime": None, "DataType": "DEMO",
         "RouteGeoJSON": None,
         "Stops": [
             {"StopID": "vsp-rtc", "Name": "APSRTC Complex", "City": "Visakhapatnam",
              "Address": "APSRTC Complex East City Bus Stop, Visakhapatnam",
              "Latitude": 17.7236785, "Longitude": 83.3081027, "Sequence": 1,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "vsp-rail", "Name": "Visakhapatnam Railway Station", "City": "Visakhapatnam",
              "Address": "Visakhapatnam Railway Station, Andhra Pradesh",
              "Latitude": 17.7222542, "Longitude": 83.2908874, "Sequence": 2,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "vja-pnbs", "Name": "APSRTC PNBS Bus Station", "City": "Vijayawada",
              "Address": "APSRTC PNBS Bus Station, Vijayawada",
              "Latitude": 16.5084477, "Longitude": 80.6151612, "Sequence": 3,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "vja-rail", "Name": "Vijayawada Railway Station", "City": "Vijayawada",
              "Address": "Railway Station Road, Vijayawada",
              "Latitude": 16.5186549, "Longitude": 80.6203889, "Sequence": 4,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "gnt-rtc", "Name": "APSRTC NTR Bus Station", "City": "Guntur",
              "Address": "APSRTC Guntur Bus Station, Guntur",
              "Latitude": 16.2954355, "Longitude": 80.4564180, "Sequence": 5,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "nlr-rtc", "Name": "APSRTC Bus Station", "City": "Nellore",
              "Address": "APSRTC Bus Station, Nellore",
              "Latitude": 14.4420244, "Longitude": 79.9773641, "Sequence": 6,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
             {"StopID": "tpty-cbs", "Name": "Central Bus Station", "City": "Tirupati",
              "Address": "APSRTC Tirupati Bus Station, Tirupati",
              "Latitude": 13.6292604, "Longitude": 79.4273996, "Sequence": 7,
              "ExpectedArrival": None, "ExpectedDeparture": None,
              "Boarding": True, "Dropping": True},
         ]},
    ]
    for route in routes:
        database.put_route(route)
        if route["Status"] == "Active":
            first_stop = route["Stops"][0]
            database.put_tracking({
                "BusID": route["BusID"], "TimeStamp": "2026-12-12T10:30:00Z",
                "Latitude": first_stop["Latitude"], "Longitude": first_stop["Longitude"],
                "NearestStop": first_stop["Name"], "Speed": 24,
                "Accuracy": None, "Heading": 90, "Source": "simulation",
            })

    from werkzeug.security import generate_password_hash
    driver = {
        "UserID": "demo-driver-001",
        "FullName": "Demo Bus Driver",
        "Email": "driver@citybus.local",
        "Phone": "9876543210",
        "PasswordHash": generate_password_hash("Driver123!"),
        "Role": "driver",
        "AssignedBusID": "BUS101",
        "CreatedAt": "2026-12-12T10:30:00Z",
    }
    database.put_user(driver)
    admin = {
        "UserID": "demo-admin-001", "FullName": "MAGIC BUS Admin",
        "Email": "admin@citybus.local", "Phone": "9876543211",
        "PasswordHash": generate_password_hash("Admin123!"), "Role": "admin",
        "AssignedBusID": "", "CreatedAt": "2026-12-12T10:30:00Z",
    }
    database.put_user(admin)


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)

    db_config = {
        "ENABLE_AWS": app.config["ENABLE_AWS"],
        "AWS_REGION": app.config["AWS_REGION"],
        "DYNAMODB_ENDPOINT_URL": app.config["DYNAMODB_ENDPOINT"],
    }
    if app.config["DATABASE_MODE"] == "sqlite":
        app.extensions["database"] = SQLiteRepository(app.config["SQLITE_PATH"])
    else:
        app.extensions["database"] = DynamoDBService(db_config)
    app.extensions["sns"] = SNSService({
        "ENABLE_AWS": app.config["ENABLE_AWS"],
        "AWS_REGION": app.config["AWS_REGION"],
        "SNS_TOPIC_ARN": app.config["SNS_TOPIC_ARN"],
    })
    seed_demo_data(app.extensions["database"])

    @app.before_request
    def initialize_csrf():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        if request.method == "POST" and request.path.startswith("/api/v1/") and not app.config.get("TESTING"):
            if session.get("role") in {"driver", "passenger", "admin"}:
                supplied = request.headers.get("X-CSRF-Token")
                if not supplied or supplied != session["csrf_token"]:
                    return {"error": "CSRF validation failed."}, 403

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(buses_bp)
    app.register_blueprint(api_bp)

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html", error=error), 404

    @app.errorhandler(500)
    def server_error(error):
        return render_template("404.html", error=error), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG", "false") == "true")
