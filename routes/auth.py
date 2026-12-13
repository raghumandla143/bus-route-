import re
import uuid
from datetime import datetime, timezone
from functools import wraps

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

auth_bp = Blueprint("auth", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login"))
            if session.get("role") != role:
                flash("You are not authorized for this page.", "danger")
                return redirect(url_for("dashboard.dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not full_name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            flash("Enter a valid name and email address.", "danger")
        elif not re.match(r"^[0-9+() -]{7,20}$", phone):
            flash("Enter a valid phone number.", "danger")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        elif password != confirm:
            flash("Passwords do not match.", "danger")
        else:
            database = current_app.extensions["database"]
            if database.get_user_by_email(email):
                flash("An account with this email already exists.", "danger")
            else:
                user = {
                    "UserID": str(uuid.uuid4()), "FullName": full_name,
                    "Email": email, "Phone": phone,
                    "PasswordHash": generate_password_hash(password),
                    "Role": "passenger", "AssignedBusID": "",
                    "CreatedAt": datetime.now(timezone.utc).isoformat(),
                }
                database.put_user(user)
                current_app.extensions["sns"].publish(
                    "MAGIC BUS - Registration Successful",
                    f"Welcome {full_name}! Your MAGIC BUS account is ready."
                )
                flash("Registration successful. Please log in.", "success")
                return redirect(url_for("auth.login"))
    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        user = current_app.extensions["database"].get_user_by_email(email)
        if not user or not check_password_hash(user["PasswordHash"], password):
            flash("Invalid email or password.", "danger")
        else:
            session.clear()
            session["user_id"] = user["UserID"]
            session["full_name"] = user["FullName"]
            session["email"] = user["Email"]
            session["phone"] = user["Phone"]
            session["role"] = user.get("Role", "passenger")
            session["assigned_bus_id"] = user.get("AssignedBusID", "")
            session.permanent = remember
            flash("Welcome back!", "success")
            if session["role"] == "driver":
                return redirect(url_for("buses.driver"))
            return redirect(url_for("dashboard.dashboard"))
    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been logged out securely.", "success")
    return redirect(url_for("index"))
