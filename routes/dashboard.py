from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from .auth import login_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def dashboard():
    database = current_app.extensions["database"]
    routes = database.get_routes()
    latest = database.get_latest_tracking()
    active = sum(route["Status"] == "Active" for route in routes)
    subscriptions = database.get_subscriptions(session["user_id"])
    history = database.get_history(session["user_id"])
    return render_template("dashboard.html", routes=routes, latest=latest,
                           active=active, subscriptions=subscriptions, history=history)


@dashboard_bp.route("/history")
@login_required
def history():
    database = current_app.extensions["database"]
    entries = database.get_history(session["user_id"])
    searches = database.get_search_history(session["user_id"])
    payments = database.get_payments(session["user_id"])
    return render_template("history.html", entries=entries, searches=searches, payments=payments)


@dashboard_bp.route("/history/searches/clear", methods=["POST"])
@login_required
def clear_search_history():
    current_app.extensions["database"].clear_search_history(session["user_id"])
    flash("Recent searches cleared.", "success")
    return redirect(url_for("dashboard.history"))


@dashboard_bp.route("/notifications", methods=["GET", "POST"])
@login_required
def notifications():
    database = current_app.extensions["database"]
    if request.method == "POST":
        bus_id = request.form.get("bus_id")
        route = next((item for item in database.get_routes() if item["BusID"] == bus_id), None)
        if not route:
            flash("Invalid bus selection.", "danger")
        else:
            subscription = {
                "SubscriptionID": f"{session['user_id']}:{bus_id}",
                "UserID": session["user_id"], "BusID": bus_id,
                "Email": session["email"], "NotificationStatus": "Subscribed",
            }
            database.put_subscription(subscription)
            flash(f"Notifications enabled for {bus_id}.", "success")
    subscriptions = database.get_subscriptions(session["user_id"])
    return render_template("notifications.html", routes=database.get_routes(),
                           subscriptions=subscriptions)


@dashboard_bp.route("/notifications/unsubscribe/<bus_id>", methods=["POST"])
@login_required
def unsubscribe(bus_id):
    current_app.extensions["database"].remove_subscription(session["user_id"], bus_id)
    flash(f"Notifications disabled for {bus_id}.", "success")
    return redirect(url_for("dashboard.notifications"))


@dashboard_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        if len(phone) < 7:
            flash("Enter a valid phone number.", "danger")
        else:
            session["phone"] = phone
            user = current_app.extensions["database"].get_user_by_email(session["email"])
            if user:
                user["Phone"] = phone
                current_app.extensions["database"].put_user(user)
            flash("Profile updated.", "success")
    return render_template("profile.html")
