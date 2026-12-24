"""DeskFlow IT helpdesk application."""
from __future__ import annotations

import importlib.util
import os
import secrets
import sqlite3
from functools import wraps
from getpass import getpass
from pathlib import Path

import click
from flask import Flask, abort, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

STATUSES = ("Open", "In Progress", "Waiting", "Resolved", "Closed")
PRIORITIES = ("Low", "Normal", "High", "Urgent")
CATEGORIES = ("Hardware", "Software", "Network", "Account Access", "Other")
ROLES = ("Admin", "Support Agent")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "Admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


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
    def load_user():
        user_id = session.get("user_id")
        g.user = get_db().execute(
            "SELECT id, name, email, role FROM users WHERE id = ? AND is_active = 1", (user_id,)
        ).fetchone() if user_id else None

    @app.before_request
    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)

    @app.before_request
    def check_csrf():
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
        click.echo("DeskFlow database initialized.")

    @app.cli.command("create-user")
    @click.option("--name", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--role", type=click.Choice(ROLES), prompt=True)
    def create_user_command(name, email, role):
        password = getpass("Password (minimum 12 characters): ")
        if len(password) < 12:
            raise click.ClickException("Password must be at least 12 characters.")
        try:
            get_db().execute(
                "INSERT INTO users (name, email, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, 1, datetime('now'))",
                (name.strip(), email.strip().lower(), generate_password_hash(password), role),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            raise click.ClickException("That email address is already registered.")
        click.echo(f"{role} account created for {email.strip().lower()}.")

    @app.get("/login")
    def login():
        if g.user:
            return redirect(url_for("dashboard"))
        return render_template("login.html", error=None, email="")

    @app.post("/login")
    def login_post():
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, name, email, password_hash, role, is_active FROM users WHERE email = ?", (email,)
        ).fetchone()
        if user is None or not user["is_active"] or not check_password_hash(user["password_hash"], password):
            return render_template("login.html", error="Email or password is incorrect.", email=email), 401
        session.clear()
        session["user_id"] = user["id"]
        session["csrf_token"] = secrets.token_urlsafe(32)
        destination = request.args.get("next", "")
        if not destination.startswith("/") or destination.startswith("//"):
            destination = url_for("dashboard")
        return redirect(destination)

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("You have been signed out.")
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def dashboard():
        db = get_db()
        status = request.args.get("status", "")
        query = request.args.get("q", "").strip()[:100]
        conditions, params = [], []
        if g.user["role"] != "Admin":
            conditions.append("assigned_to = ?")
            params.append(g.user["id"])
        if status in STATUSES:
            conditions.append("status = ?")
            params.append(status)
        if query:
            conditions.append("(title LIKE ? OR requester LIKE ? OR description LIKE ?)")
            params.extend([f"%{query}%"] * 3)
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        total = db.execute(f"SELECT COUNT(*) AS count FROM tickets{where}", params).fetchone()["count"]
        per_page = 10
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page
        tickets = db.execute(
            f"""SELECT tickets.*, users.name AS assignee_name
                FROM tickets LEFT JOIN users ON users.id = tickets.assigned_to
                {where}
                ORDER BY CASE tickets.priority WHEN 'Urgent' THEN 0 WHEN 'High' THEN 1 WHEN 'Normal' THEN 2 ELSE 3 END,
                         tickets.updated_at DESC, tickets.id DESC
                LIMIT ? OFFSET ?""",
            [*params, per_page, offset],
        ).fetchall()
        visibility = " WHERE assigned_to = ?" if g.user["role"] != "Admin" else ""
        stats_params = [g.user["id"]] if visibility else []
        stats = {row["status"]: row["count"] for row in db.execute(
            f"SELECT status, COUNT(*) AS count FROM tickets{visibility} GROUP BY status", stats_params
        )}
        return render_template(
            "dashboard.html", tickets=tickets, stats=stats, statuses=STATUSES,
            selected_status=status, query=query, page=page, total_pages=total_pages, total=total,
        )

    @app.route("/tickets/new", methods=["GET", "POST"])
    @login_required
    def new_ticket():
        errors = []
        values = {"title": "", "description": "", "requester": g.user["name"], "category": "Other", "priority": "Normal"}
        if request.method == "POST":
            values = {key: request.form.get(key, "").strip() for key in values}
            errors = validate_ticket(values)
            if not errors:
                db = get_db()
                assigned_to = g.user["id"] if g.user["role"] == "Support Agent" else None
                cursor = db.execute(
                    "INSERT INTO tickets (title, description, requester, category, priority, status, assigned_to, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'Open', ?, datetime('now'), datetime('now'))",
                    (values["title"], values["description"], values["requester"], values["category"], values["priority"], assigned_to),
                )
                record_event(db, cursor.lastrowid, g.user["name"], "created", "Ticket created.")
                db.commit()
                return redirect(url_for("ticket_detail", ticket_id=cursor.lastrowid))
        return render_template("new_ticket.html", values=values, errors=errors, categories=CATEGORIES, priorities=PRIORITIES)

    @app.get("/tickets/<int:ticket_id>")
    @login_required
    def ticket_detail(ticket_id: int):
        db = get_db()
        ticket = db.execute("SELECT tickets.*, users.name AS assignee_name FROM tickets LEFT JOIN users ON users.id = tickets.assigned_to WHERE tickets.id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            abort(404)
        ensure_ticket_access(ticket)
        activities = db.execute("""
            SELECT id, 'comment' AS kind, author AS actor, body AS message, created_at
            FROM comments WHERE ticket_id = ?
            UNION ALL
            SELECT id, event_type AS kind, actor, message, created_at
            FROM ticket_events WHERE ticket_id = ?
            ORDER BY created_at ASC, id ASC
        """, (ticket_id, ticket_id)).fetchall()
        agents = db.execute("SELECT id, name FROM users WHERE role = 'Support Agent' AND is_active = 1 ORDER BY name").fetchall() if g.user["role"] == "Admin" else []
        return render_template("ticket_detail.html", ticket=ticket, activities=activities, statuses=STATUSES, priorities=PRIORITIES, agents=agents)

    @app.post("/tickets/<int:ticket_id>/update")
    @login_required
    def update_ticket(ticket_id: int):
        status = request.form.get("status", "")
        priority = request.form.get("priority", "")
        if status not in STATUSES or priority not in PRIORITIES:
            abort(400, description="Choose a valid status and priority.")
        db = get_db()
        ticket = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            abort(404)
        ensure_ticket_access(ticket)
        old_status = ticket["status"]
        old_priority = ticket["priority"]
        old_assignee_id = ticket["assigned_to"]
        new_assignee_id = old_assignee_id
        if g.user["role"] == "Admin":
            raw_assignee = request.form.get("assigned_to", "")
            if raw_assignee == "":
                assignee_id = None
            else:
                try:
                    assignee_id = int(raw_assignee)
                except ValueError:
                    abort(400, description="Choose a valid Support Agent.")
                assignee = db.execute("SELECT id FROM users WHERE id = ? AND role = 'Support Agent' AND is_active = 1", (assignee_id,)).fetchone()
                if assignee is None:
                    abort(400, description="Choose an active Support Agent.")
            new_assignee_id = assignee_id
            db.execute("UPDATE tickets SET status = ?, priority = ?, assigned_to = ?, updated_at = datetime('now') WHERE id = ?", (status, priority, assignee_id, ticket_id))
        else:
            db.execute("UPDATE tickets SET status = ?, priority = ?, updated_at = datetime('now') WHERE id = ?", (status, priority, ticket_id))
        if old_status != status:
            record_event(db, ticket_id, g.user["name"], "status", f"Status changed from {old_status} to {status}.")
        if old_priority != priority:
            record_event(db, ticket_id, g.user["name"], "priority", f"Priority changed from {old_priority} to {priority}.")
        if old_assignee_id != new_assignee_id:
            if new_assignee_id is None:
                assignee_label = "Unassigned"
            else:
                assignee_row = db.execute("SELECT name FROM users WHERE id = ?", (new_assignee_id,)).fetchone()
                assignee_label = assignee_row["name"]
            record_event(db, ticket_id, g.user["name"], "assignment", f"Assigned to {assignee_label}.")
        db.commit()
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    @app.post("/tickets/<int:ticket_id>/comments")
    @login_required
    def add_comment(ticket_id: int):
        author = g.user["name"]
        body = request.form.get("body", "").strip()
        if not body or len(body) > 2000:
            abort(400, description="Provide a comment of 1–2,000 characters.")
        db = get_db()
        ticket = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            abort(404)
        ensure_ticket_access(ticket)
        db.execute(
            "INSERT INTO comments (ticket_id, author, body, created_at) VALUES (?, ?, ?, datetime('now'))",
            (ticket_id, author, body),
        )
        db.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (ticket_id,))
        db.commit()
        return redirect(url_for("ticket_detail", ticket_id=ticket_id) + "#activity")

    @app.get("/api/tickets")
    @login_required
    def api_tickets():
        # Keep API pagination bounded so clients cannot request unbounded result sets.
        try:
            page = int(request.args.get("page", "1"))
            per_page = int(request.args.get("per_page", "10"))
        except (TypeError, ValueError):
            abort(400, description="Page and per_page must be integers.")
        if page < 1:
            abort(400, description="Page must be at least 1.")
        if not 1 <= per_page <= 50:
            abort(400, description="per_page must be between 1 and 50.")

        status = request.args.get("status", "").strip()
        if status and status not in STATUSES:
            abort(400, description="Choose a valid ticket status.")
        query = request.args.get("q", "").strip()
        if len(query) > 100:
            abort(400, description="Search query must be 100 characters or fewer.")

        conditions, params = [], []
        if g.user["role"] != "Admin":
            conditions.append("assigned_to = ?")
            params.append(g.user["id"])
        if status:
            conditions.append("status = ?")
            params.append(status)
        if query:
            conditions.append("(title LIKE ? OR requester LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        db = get_db()
        total = db.execute(f"SELECT COUNT(*) AS count FROM tickets{where}", params).fetchone()["count"]
        total_pages = (total + per_page - 1) // per_page
        if total and page > total_pages:
            abort(400, description="Page exceeds the available result pages.")
        offset = (page - 1) * per_page
        rows = db.execute(
            f"""SELECT id, title, requester, category, priority, status, created_at, updated_at
                FROM tickets{where}
                ORDER BY id DESC LIMIT ? OFFSET ?""",
            [*params, per_page, offset],
        ).fetchall()
        return jsonify({
            "items": [dict(row) for row in rows],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "total_pages": total_pages,
            },
            "filters": {"status": status or None, "q": query or None},
        })

    @app.get("/admin/users")
    @admin_required
    def admin_users():
        users = get_db().execute("SELECT id, name, email, role, is_active, created_at FROM users ORDER BY id").fetchall()
        return render_template("admin_users.html", users=users)

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/"):
            return jsonify(error="bad_request", message=getattr(error, "description", "Bad request")), 400
        return render_template("error.html", code=400, message=getattr(error, "description", "Bad request")), 400

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", code=403, message="You do not have permission to access this page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="not_found", message="Ticket not found"), 404
        return render_template("error.html", code=404, message="The requested page or ticket could not be found."), 404

    return app


def ensure_ticket_access(ticket: sqlite3.Row) -> None:
    if g.user["role"] != "Admin" and ticket["assigned_to"] != g.user["id"]:
        abort(403)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        db = sqlite3.connect(current_app.config["DATABASE"])
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def init_db() -> None:
    """Apply every unapplied, ordered schema migration to the current database."""
    db = get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)
    db.commit()

    migration_dir = Path(__file__).parent / "migrations"
    migration_files = sorted(migration_dir.glob("v[0-9][0-9][0-9][0-9]_*.py"))
    for migration_file in migration_files:
        version = migration_file.stem
        already_applied = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
        ).fetchone()
        if already_applied:
            continue

        spec = importlib.util.spec_from_file_location(
            f"deskflow_migration_{version}", migration_file
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Could not load database migration: {version}")
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        try:
            db.execute("BEGIN IMMEDIATE")
            migration.upgrade(db)
            db.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)", (version,)
            )
            db.commit()
        except Exception:
            db.rollback()
            raise


def record_event(db: sqlite3.Connection, ticket_id: int, actor: str, event_type: str, message: str) -> None:
    """Append a human-readable event to a ticket's activity history."""
    db.execute(
        "INSERT INTO ticket_events (ticket_id, actor, event_type, message, created_at) VALUES (?, ?, ?, ?, datetime('now'))",
        (ticket_id, actor, event_type, message),
    )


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
