import pytest
from werkzeug.security import generate_password_hash
from deskflow import create_app, init_db


@pytest.fixture()
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE": str(tmp_path / "test.sqlite3")})
    with app.app_context():
        init_db()
        from deskflow import get_db
        get_db().execute(
            "INSERT INTO users (name, email, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, 1, datetime('now'))",
            ("Test Agent", "agent@example.test", generate_password_hash("correct-horse-battery"), "Support Agent"),
        )
        get_db().execute(
            "INSERT INTO users (name, email, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, 1, datetime('now'))",
            ("Test Admin", "admin@example.test", generate_password_hash("admin-password-long"), "Admin"),
        )
        get_db().commit()
    yield app


@pytest.fixture()
def guest_client(app):
    return app.test_client()


@pytest.fixture()
def client(guest_client):
    guest_client.get("/login")
    with guest_client.session_transaction() as session:
        token = session["csrf_token"]
    guest_client.post("/login", data={"csrf_token": token, "email": "agent@example.test", "password": "correct-horse-battery"})
    return guest_client


@pytest.fixture()
def admin_client(app):
    client = app.test_client()
    client.get("/login")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    client.post("/login", data={"csrf_token": token, "email": "admin@example.test", "password": "admin-password-long"})
    return client


@pytest.fixture()
def csrf_token(client):
    with client.session_transaction() as session:
        return session["csrf_token"]
