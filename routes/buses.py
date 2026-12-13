from flask import Blueprint, current_app, render_template, request, session, abort, flash, redirect, url_for
from .auth import login_required, role_required
from config import SERVICE_TYPES

buses_bp = Blueprint("buses", __name__)


@buses_bp.route("/routes")
def routes():
    database = current_app.extensions["database"]
    source = request.args.get("source", "").strip().lower()
    destination = request.args.get("destination", "").strip().lower()
    routes = database.get_routes()
    if source:
        routes = [route for route in routes if source in route["Source"].lower()]
    if destination:
        routes = [route for route in routes if destination in route["Destination"].lower()]
    return render_template("routes.html", routes=routes)


@buses_bp.route("/tracking")
def tracking():
    database = current_app.extensions["database"]
    routes = database.get_routes()
    bus_query = request.args.get("bus", "").strip().upper()
    pnr_query = request.args.get("pnr", "").strip().upper()
    if bus_query:
        routes = [route for route in routes
                  if bus_query in route["BusID"].upper()
                  or bus_query in route["BusNumber"].upper()]
    if pnr_query and session.get("user_id"):
        passenger_bookings = database.get_bookings(session["user_id"])
        trip_ids = {
            str(booking.get("TripID", "")).upper()
            for booking in passenger_bookings
            if pnr_query in {
                str(booking.get("PNR", "")).upper(),
                str(booking.get("BookingID", "")).upper(),
            }
        }
        routes = [route for route in routes if route["BusID"].upper() in trip_ids]
    latest = database.get_latest_tracking()
    return render_template("tracking.html", routes=routes, latest=latest)


@buses_bp.route("/search")
def search():
    source = request.args.get("from", "").strip()
    destination = request.args.get("to", "").strip()
    service_type = request.args.get("service_type", "").strip()
    travel_date = request.args.get("journey_date", "").strip()
    passengers = request.args.get("passengers", "1").strip()
    database = current_app.extensions["database"]
    routes = database.get_routes()
    search_error = None
    if service_type and service_type not in SERVICE_TYPES:
        search_error = "Choose a valid bus service type."
        routes = []
    if source or destination:
        if session.get("user_id"):
            database.put_search_history({
                "UserID": session["user_id"],
                "From": source,
                "To": destination,
                "JourneyDate": travel_date,
                "Passengers": passengers,
            })
    if not search_error and source:
        routes = [route for route in routes if source.lower() in route["Source"].lower()]
    if not search_error and destination:
        routes = [route for route in routes if destination.lower() in route["Destination"].lower()]
    if not search_error and service_type and service_type != "All Bus Types":
        routes = [
            route for route in routes
            if service_type.lower() in {
                str(route.get("ServiceType") or "").lower(),
                str(route.get("ServiceCategory") or "").lower(),
            }
        ]
    for route in routes:
        seats = database.get_seats(route["BusID"])
        route["AvailableSeats"] = sum(seat["Status"] == "available" for seat in seats)
        route["DemoFare"] = 500
    return render_template(
        "search.html",
        routes=routes,
        cities=getattr(database, "cities", []),
        service_types=SERVICE_TYPES,
        search_error=search_error,
    )


@buses_bp.route("/apsrtc")
@login_required
def apsrtc():
    routes = current_app.extensions["database"].get_routes()
    return render_template("apsrtc.html", routes=routes)


@buses_bp.route("/cities")
def cities():
    database = current_app.extensions["database"]
    return render_template("cities.html", cities=getattr(database, "cities", []))


@buses_bp.route("/my-bookings")
@login_required
def my_bookings():
    database = current_app.extensions["database"]
    bookings = database.get_bookings(session["user_id"])
    return render_template("bookings.html", bookings=bookings)


@buses_bp.route("/book/<bus_id>")
@login_required
def booking(bus_id):
    database = current_app.extensions["database"]
    route = database.get_route(bus_id.upper())
    if not route:
        abort(404)
    seats = database.get_seats(route["BusID"])
    journey_date = request.args.get("journey_date", "").strip()
    passengers = request.args.get("passengers", "1").strip()
    return render_template(
        "booking.html",
        route=route,
        seats=seats,
        journey_date=journey_date,
        passengers=passengers,
    )


@buses_bp.route("/bookings/<booking_id>/ticket")
@login_required
def digital_ticket(booking_id):
    database = current_app.extensions["database"]
    booking = database.get_booking(booking_id)
    if not booking or booking["UserID"] != session["user_id"]:
        abort(404)
    return render_template("ticket.html", booking=booking)


@buses_bp.route("/admin")
@role_required("admin")
def admin():
    database = current_app.extensions["database"]
    return render_template("admin.html", routes=database.get_routes(),
                           cities=getattr(database, "cities", []),
                           users=[])


@buses_bp.route("/admin/stops", methods=["POST"])
@role_required("admin")
def admin_add_stop():
    database = current_app.extensions["database"]
    bus_id = request.form.get("bus_id", "").strip().upper()
    route = database.get_route(bus_id)
    if not route:
        flash("Invalid bus route.", "danger")
        return redirect(url_for("buses.admin"))
    try:
        latitude = float(request.form.get("latitude", ""))
        longitude = float(request.form.get("longitude", ""))
    except (TypeError, ValueError):
        flash("Latitude and longitude must be numeric.", "danger")
        return redirect(url_for("buses.admin"))
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        flash("Latitude or longitude is outside valid geographic limits.", "danger")
        return redirect(url_for("buses.admin"))
    name = request.form.get("name", "").strip()
    city = request.form.get("city", "").strip()
    address = request.form.get("address", "").strip()
    if not name or not city:
        flash("Stop name and city are required.", "danger")
        return redirect(url_for("buses.admin"))
    stop = {
        "StopID": request.form.get("stop_id", "").strip() or None,
        "Name": name,
        "City": city,
        "Address": address,
        "Latitude": latitude,
        "Longitude": longitude,
        "Sequence": int(request.form.get("sequence") or len(route.get("Stops", [])) + 1),
        "ExpectedArrival": request.form.get("expected_arrival", "").strip() or None,
        "ExpectedDeparture": request.form.get("expected_departure", "").strip() or None,
        "Boarding": request.form.get("boarding") == "on",
        "Dropping": request.form.get("dropping") == "on",
    }
    if stop["StopID"] is None:
        stop.pop("StopID")
    database.put_stop(bus_id, stop)
    flash("Bus stop saved.", "success")
    return redirect(url_for("buses.admin"))


@buses_bp.route("/admin/stops/<bus_id>/<stop_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_stop(bus_id, stop_id):
    current_app.extensions["database"].remove_stop(bus_id.upper(), stop_id)
    flash("Bus stop removed.", "success")
    return redirect(url_for("buses.admin"))


@buses_bp.route("/driver")
@role_required("driver")
def driver():
    database = current_app.extensions["database"]
    assigned = session.get("assigned_bus_id")
    route = database.get_route(assigned) if assigned else None
    latest = database.get_latest_tracking(assigned) if assigned else None
    return render_template("driver.html", route=route, latest=latest)
