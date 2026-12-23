from deskflow import get_db


def payload(token, **overrides):
    data = {"csrf_token": token, "title": "Office Wi-Fi disconnects", "description": "The laptop disconnects from the office wireless network every few minutes.", "requester": "Alex Morgan", "category": "Network", "priority": "High"}
    data.update(overrides)
    return data


def create_ticket(client, token, **overrides):
    return client.post("/tickets/new", data=payload(token, **overrides), follow_redirects=True)


def test_dashboard_loads_and_sets_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Helpdesk dashboard" in response.data
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in response.headers


def test_create_ticket_and_show_on_dashboard(client, csrf_token):
    response = create_ticket(client, csrf_token)
    assert response.status_code == 200
    assert b"Office Wi-Fi disconnects" in response.data
    assert b"Test Agent" in response.data


def test_ticket_validation_rejects_short_title(client, csrf_token):
    response = client.post("/tickets/new", data=payload(csrf_token, title="bad"))
    assert response.status_code == 200
    assert b"Title must be between 5 and 120 characters" in response.data


def test_csrf_token_is_required(client):
    response = client.post("/tickets/new", data=payload("wrong-token"))
    assert response.status_code == 400


def test_ticket_status_and_priority_can_be_updated(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post("/tickets/1/update", data={"csrf_token": csrf_token, "status": "In Progress", "priority": "Urgent"}, follow_redirects=True)
    assert response.status_code == 200
    assert b"In Progress" in response.data and b"Urgent" in response.data


def test_invalid_status_is_rejected(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post("/tickets/1/update", data={"csrf_token": csrf_token, "status": "Arbitrary", "priority": "Urgent"})
    assert response.status_code == 400


def test_comment_is_saved_and_displayed(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post("/tickets/1/comments", data={"csrf_token": csrf_token, "body": "I am checking the network access point."}, follow_redirects=True)
    assert response.status_code == 200
    assert b"I am checking the network access point." in response.data


def test_json_api_lists_tickets_without_description(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.get("/api/tickets")
    assert response.status_code == 200
    ticket = response.get_json()[0]
    assert ticket["title"] == "Office Wi-Fi disconnects"
    assert "description" not in ticket


def test_unknown_ticket_returns_404(client):
    assert client.get("/tickets/999").status_code == 404


def test_filter_and_search(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.get("/?status=Open&q=Wi-Fi")
    assert response.status_code == 200
    assert b"Office Wi-Fi disconnects" in response.data


def test_dashboard_requires_login(guest_client):
    response = guest_client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_login_rejects_invalid_password(guest_client):
    guest_client.get("/login")
    with guest_client.session_transaction() as session:
        token = session["csrf_token"]
    response = guest_client.post("/login", data={"csrf_token": token, "email": "agent@example.test", "password": "incorrect"})
    assert response.status_code == 401
    assert b"Email or password is incorrect" in response.data


def test_login_and_logout(guest_client):
    guest_client.get("/login")
    with guest_client.session_transaction() as session:
        token = session["csrf_token"]
    response = guest_client.post("/login", data={"csrf_token": token, "email": "agent@example.test", "password": "correct-horse-battery"})
    assert response.status_code == 302
    assert guest_client.get("/").status_code == 200
    with guest_client.session_transaction() as session:
        token = session["csrf_token"]
    guest_client.post("/logout", data={"csrf_token": token})
    assert guest_client.get("/", follow_redirects=False).status_code == 302


def test_support_agent_cannot_open_admin_users(client):
    assert client.get("/admin/users").status_code == 403


def test_admin_can_view_user_roles(admin_client):
    response = admin_client.get("/admin/users")
    assert response.status_code == 200
    assert b"Support Agent" in response.data
    assert b"Admin" in response.data
