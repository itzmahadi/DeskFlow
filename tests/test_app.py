from deskflow import get_db


def payload(token, **overrides):
    data = {
        "csrf_token": token,
        "title": "Office Wi-Fi disconnects",
        "description": "The laptop disconnects from the office wireless network every few minutes.",
        "requester": "Alex Morgan",
        "category": "Network",
        "priority": "High",
    }
    data.update(overrides)
    return data


def create_ticket(client, token, **overrides):
    response = client.post("/tickets/new", data=payload(token, **overrides), follow_redirects=True)
    return response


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
    assert b"Alex Morgan" in response.data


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
    assert b"In Progress" in response.data
    assert b"Urgent" in response.data


def test_invalid_status_is_rejected(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post("/tickets/1/update", data={"csrf_token": csrf_token, "status": "Arbitrary", "priority": "Urgent"})
    assert response.status_code == 400


def test_comment_is_saved_and_displayed(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post("/tickets/1/comments", data={"csrf_token": csrf_token, "author": "Sam Support", "body": "I am checking the network access point."}, follow_redirects=True)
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
    response = client.get("/tickets/999")
    assert response.status_code == 404


def test_filter_and_search(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.get("/?status=Open&q=Wi-Fi")
    assert response.status_code == 200
    assert b"Office Wi-Fi disconnects" in response.data
