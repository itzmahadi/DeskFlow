"""DeskFlow IT helpdesk application."""

from __future__ import annotations

import os
import secrets
import sqlite3
from pathlib import Path

from flask import Flask, abort, current_app, g, jsonify, redirect, render_template, request, session, url_for

STATUSES = ("Open", "In Progress", "Waiting", "Resolved", "Closed")
PRIORITIES = ("Low", "Normal", "High", "Urgent")
CATEGORIES = ("Hardware", "Software", "Network", "Account Access", "Other")


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("DESKFLOW_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("DESKFLOW_DATABASE") or str(Path(app.instance_path) / "deskflow.sqlite3"),
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    @app.before_request
    def csrf_token() -> None:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)

    @app.before_request
    def check_csrf() -> None:
        if request.method == "POST":
            supplied = request.form.get("csrf_token", "")
            expected = session.get("csrf_token", "")
            if not supplied or not secrets.compare_digest(supplied, expected):
                abort(400, description="Invalid form token. Refresh the page and try again.")

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.cli.command("init-db")
    def init_db_command():
        init_db()
        print("DeskFlow database initialized.")

    @app.get("/")
    def dashboard():
        db = get_db()
        status = request.args.get("status", "")
        query = request.args.get("q", "").strip()[:100]
        conditions, params = [], []
        if status in STATUSES:
            conditions.append("status = ?")
            params.append(status)
        if query:
            conditions.append("(title LIKE ? OR requester LIKE ? OR description LIKE ?)")
            params.extend([f"%{query}%"] * 3)
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        tickets = db.execute(f"SELECT * FROM tickets{where} ORDER BY CASE priority WHEN 'Urgent' THEN 0 WHEN 'High' THEN 1 WHEN 'Normal' THEN 2 ELSE 3 END, updated_at DESC", params).fetchall()
        stats = {row["status"]: row["count"] for row in db.execute("SELECT status, COUNT(*) AS count FROM tickets GROUP BY status")}
        return render_template("dashboard.html", tickets=tickets, stats=stats, statuses=STATUSES, selected_status=status, query=query)

    @app.route("/tickets/new", methods=["GET", "POST"])
    def new_ticket():
        errors = []
        values = {"title": "", "description": "", "requester": "", "category": "Other", "priority": "Normal"}
        if request.method == "POST":
            values = {key: request.form.get(key, "").strip() for key in values}
            errors = validate_ticket(values)
            if not errors:
                db = get_db()
                cursor = db.execute(
                    "INSERT INTO tickets (title, description, requester, category, priority, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'Open', datetime('now'), datetime('now'))",
                    (values["title"], values["description"], values["requester"], values["category"], values["priority"]),
                )
                db.commit()
                return redirect(url_for("ticket_detail", ticket_id=cursor.lastrowid))
        return render_template("new_ticket.html", values=values, errors=errors, categories=CATEGORIES, priorities=PRIORITIES)

    @app.get("/tickets/<int:ticket_id>")
    def ticket_detail(ticket_id: int):
        db = get_db()
        ticket = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            abort(404)
        comments = db.execute("SELECT * FROM comments WHERE ticket_id = ? ORDER BY created_at ASC, id ASC", (ticket_id,)).fetchall()
        return render_template("ticket_detail.html", ticket=ticket, comments=comments, statuses=STATUSES, priorities=PRIORITIES)

    @app.post("/tickets/<int:ticket_id>/update")
    def update_ticket(ticket_id: int):
        status = request.form.get("status", "")
        priority = request.form.get("priority", "")
        if status not in STATUSES or priority not in PRIORITIES:
            abort(400, description="Choose a valid status and priority.")
        db = get_db()
        exists = db.execute("SELECT id FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if exists is None:
            abort(404)
        db.execute("UPDATE tickets SET status = ?, priority = ?, updated_at = datetime('now') WHERE id = ?", (status, priority, ticket_id))
        db.commit()
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    @app.post("/tickets/<int:ticket_id>/comments")
    def add_comment(ticket_id: int):
        author = request.form.get("author", "").strip()
        body = request.form.get("body", "").strip()
        if not author or len(author) > 80 or not body or len(body) > 2000:
            abort(400, description="Provide an author (max 80 characters) and comment (max 2,000 characters).")
        db = get_db()
        exists = db.execute("SELECT id FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if exists is None:
            abort(404)
        db.execute("INSERT INTO comments (ticket_id, author, body, created_at) VALUES (?, ?, ?, datetime('now'))", (ticket_id, author, body))
        db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
        db.commit()
        return redirect(url_for("ticket_detail", ticket_id=ticket_id) + "#activity")

    @app.get("/api/tickets")
    def api_tickets():
        rows = get_db().execute("SELECT id, title, requester, category, priority, status, created_at, updated_at FROM tickets ORDER BY id DESC").fetchall()
        return jsonify([dict(row) for row in rows])

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/"):
            return jsonify(error="bad_request", message=getattr(error, "description", "Bad request")), 400
        return render_template("error.html", code=400, message=getattr(error, "description", "Bad request")), 400

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="not_found", message="Ticket not found"), 404
        return render_template("error.html", code=404, message="The requested page or ticket could not be found."), 404

    return app


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        db = sqlite3.connect(current_app.config["DATABASE"])
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def init_db() -> None:
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(title) BETWEEN 5 AND 120),
            description TEXT NOT NULL CHECK(length(description) BETWEEN 10 AND 5000),
            requester TEXT NOT NULL CHECK(length(requester) BETWEEN 2 AND 80),
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
        CREATE INDEX IF NOT EXISTS idx_tickets_priority ON tickets(priority);
        CREATE INDEX IF NOT EXISTS idx_comments_ticket_id ON comments(ticket_id);
    """)
    db.commit()


def validate_ticket(values: dict[str, str]) -> list[str]:
    errors = []
    if not 5 <= len(values["title"]) <= 120:
        errors.append("Title must be between 5 and 120 characters.")
    if not 10 <= len(values["description"]) <= 5000:
        errors.append("Description must be between 10 and 5,000 characters.")
    if not 2 <= len(values["requester"]) <= 80:
        errors.append("Requester name must be between 2 and 80 characters.")
    if values["category"] not in CATEGORIES:
        errors.append("Choose a valid category.")
    if values["priority"] not in PRIORITIES:
        errors.append("Choose a valid priority.")
    return errors
