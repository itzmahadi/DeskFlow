import sqlite3

from deskflow import get_db, init_db


def test_fresh_database_applies_all_ordered_migrations(app):
    with app.app_context():
        init_db()
        db = get_db()
        versions = [
            row["version"]
            for row in db.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
        assert versions == [
            "v0001_initial_schema",
            "v0002_ticket_assignment",
            "v0003_ticket_activity_events",
        ]
        ticket_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(tickets)")
        }
        assert "assigned_to" in ticket_columns
        assert db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'ticket_events'"
        ).fetchone()


def test_legacy_database_upgrade_preserves_existing_users_and_tickets(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database)
    connection.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Admin', 'Support Agent')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE tickets (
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
        CREATE TABLE comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        INSERT INTO users (name, email, password_hash, role, is_active, created_at)
        VALUES ('Legacy Admin', 'legacy@example.test', 'hash-placeholder', 'Admin', 1, '2026-01-01');
        INSERT INTO tickets (title, description, requester, category, priority, status, created_at, updated_at)
        VALUES ('Legacy network ticket', 'A pre-migration ticket that must remain available.', 'Legacy User', 'Network', 'High', 'Open', '2026-01-01', '2026-01-01');
    """)
    connection.commit()
    connection.close()

    from deskflow import create_app

    legacy_app = create_app({
        "TESTING": True,
        "SECRET_KEY": "migration-test-secret",
        "DATABASE": str(database),
    })
    with legacy_app.app_context():
        init_db()
        db = get_db()
        user = db.execute(
            "SELECT name, email FROM users WHERE email = 'legacy@example.test'"
        ).fetchone()
        ticket = db.execute(
            "SELECT title, description, status, assigned_to FROM tickets WHERE id = 1"
        ).fetchone()
        assert user["name"] == "Legacy Admin"
        assert ticket["title"] == "Legacy network ticket"
        assert ticket["description"].startswith("A pre-migration ticket")
        assert ticket["status"] == "Open"
        assert ticket["assigned_to"] is None
        assert db.execute("SELECT COUNT(*) AS count FROM ticket_events").fetchone()["count"] == 0


def test_running_migrations_twice_is_safe(app):
    with app.app_context():
        init_db()
        init_db()
        db = get_db()
        assert db.execute("SELECT COUNT(*) AS count FROM schema_migrations").fetchone()["count"] == 3
