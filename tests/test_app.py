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
    data = response.get_json()
    ticket = data["items"][0]
    assert ticket["title"] == "Office Wi-Fi disconnects"
    assert "description" not in ticket
    assert data["pagination"] == {"page": 1, "per_page": 10, "total": 1, "total_pages": 1}


def test_api_paginates_ticket_results(admin_client):
    for index in range(12):
        _create_as_admin(admin_client, f"API pagination ticket {index:02d}")
    first = admin_client.get("/api/tickets?per_page=10")
    second = admin_client.get("/api/tickets?page=2&per_page=10")
    assert first.status_code == second.status_code == 200
    first_data, second_data = first.get_json(), second.get_json()
    assert len(first_data["items"]) == 10
    assert len(second_data["items"]) == 2
    assert first_data["pagination"]["total"] == 12
    assert second_data["pagination"]["page"] == 2


def test_api_search_and_status_filters(admin_client):
    first_id = _create_as_admin(admin_client, "Network printer unavailable")
    _create_as_admin(admin_client, "Hardware keyboard issue")
    token = _csrf(admin_client)
    admin_client.post(
        f"/tickets/{first_id}/update",
        data={"csrf_token": token, "status": "In Progress", "priority": "High", "assigned_to": ""},
    )
    response = admin_client.get("/api/tickets?q=Network&status=In%20Progress")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data["items"]) == 1
    assert data["items"][0]["title"] == "Network printer unavailable"
    assert data["filters"] == {"status": "In Progress", "q": "Network"}


def test_api_support_agent_only_sees_assigned_tickets(client, admin_client):
    assigned_id = _create_as_admin(admin_client, "Agent assigned API ticket")
    _create_as_admin(admin_client, "Admin only API ticket")
    admin_client.post(
        f"/tickets/{assigned_id}/update",
        data={"csrf_token": _csrf(admin_client), "status": "Open", "priority": "Normal", "assigned_to": str(_agent_id(admin_client))},
    )
    response = client.get("/api/tickets")
    assert response.status_code == 200
    items = response.get_json()["items"]
    assert [item["title"] for item in items] == ["Agent assigned API ticket"]


def test_api_rejects_invalid_pagination_and_filters(admin_client):
    assert admin_client.get("/api/tickets?page=0").status_code == 400
    assert admin_client.get("/api/tickets?per_page=1000").status_code == 400
    assert admin_client.get("/api/tickets?page=abc").status_code == 400
    assert admin_client.get("/api/tickets?status=Unknown").status_code == 400


def test_api_requires_login(guest_client):
    response = guest_client.get("/api/tickets")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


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



def _csrf(client):
    with client.session_transaction() as session:
        return session["csrf_token"]


def _create_as_admin(admin_client, title):
    token = _csrf(admin_client)
    response = admin_client.post("/tickets/new", data=payload(token, title=title), follow_redirects=False)
    assert response.status_code == 302
    return int(response.headers["Location"].rsplit("/", 1)[1])


def _agent_id(client):
    with client.application.app_context():
        from deskflow import get_db
        return get_db().execute("SELECT id FROM users WHERE email = 'agent@example.test'").fetchone()["id"]


def test_admin_can_assign_ticket_to_support_agent(admin_client):
    ticket_id = _create_as_admin(admin_client, "Assigned network request")
    token = _csrf(admin_client)
    response = admin_client.post(
        f"/tickets/{ticket_id}/update",
        data={"csrf_token": token, "status": "In Progress", "priority": "High", "assigned_to": str(_agent_id(admin_client))},
    )
    assert response.status_code == 302
    detail = admin_client.get(f"/tickets/{ticket_id}")
    assert detail.status_code == 200
    assert b"Test Agent" in detail.data


def test_support_agent_dashboard_only_shows_assigned_tickets(client, admin_client):
    assigned_id = _create_as_admin(admin_client, "Assigned network request")
    _create_as_admin(admin_client, "Unassigned hardware request")
    token = _csrf(admin_client)
    admin_client.post(
        f"/tickets/{assigned_id}/update",
        data={"csrf_token": token, "status": "Open", "priority": "Normal", "assigned_to": str(_agent_id(admin_client))},
    )
    dashboard = client.get("/")
    assert b"Assigned network request" in dashboard.data
    assert b"Unassigned hardware request" not in dashboard.data


def test_support_agent_cannot_open_unassigned_ticket(client, admin_client):
    ticket_id = _create_as_admin(admin_client, "Private unassigned request")
    response = client.get(f"/tickets/{ticket_id}")
    assert response.status_code == 403


def test_support_agent_cannot_change_ticket_assignment(client, admin_client):
    ticket_id = _create_as_admin(admin_client, "Assigned network request")
    token = _csrf(admin_client)
    agent_id = _agent_id(admin_client)
    admin_client.post(
        f"/tickets/{ticket_id}/update",
        data={"csrf_token": token, "status": "Open", "priority": "Normal", "assigned_to": str(agent_id)},
    )
    agent_token = _csrf(client)
    response = client.post(
        f"/tickets/{ticket_id}/update",
        data={"csrf_token": agent_token, "status": "In Progress", "priority": "High", "assigned_to": ""},
    )
    assert response.status_code == 302
    with client.application.app_context():
        from deskflow import get_db
        assigned_to = get_db().execute("SELECT assigned_to FROM tickets WHERE id = ?", (ticket_id,)).fetchone()["assigned_to"]
    assert assigned_to == agent_id



def test_ticket_creation_is_recorded_in_activity_timeline(client, csrf_token):
    response = create_ticket(client, csrf_token)
    assert response.status_code == 200
    assert b"Ticket created." in response.data
    assert b"Test Agent" in response.data


def test_status_and_priority_changes_are_recorded(admin_client):
    ticket_id = _create_as_admin(admin_client, "Track ticket changes")
    token = _csrf(admin_client)
    response = admin_client.post(
        f"/tickets/{ticket_id}/update",
        data={"csrf_token": token, "status": "In Progress", "priority": "Urgent", "assigned_to": ""},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Status changed from Open to In Progress." in response.data
    assert b"Priority changed from High to Urgent." in response.data


def test_assignment_change_is_recorded_in_activity_timeline(admin_client):
    ticket_id = _create_as_admin(admin_client, "Track assignment change")
    token = _csrf(admin_client)
    admin_client.post(
        f"/tickets/{ticket_id}/update",
        data={"csrf_token": token, "status": "Open", "priority": "High", "assigned_to": str(_agent_id(admin_client))},
    )
    response = admin_client.get(f"/tickets/{ticket_id}")
    assert response.status_code == 200
    assert b"Assigned to Test Agent." in response.data
    assert b"Assignment" in response.data


def test_comment_and_system_events_share_activity_timeline(client, csrf_token):
    create_ticket(client, csrf_token)
    response = client.post(
        "/tickets/1/comments",
        data={"csrf_token": csrf_token, "body": "I am checking the network access point."},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Ticket created." in response.data
    assert b"I am checking the network access point." in response.data



def test_dashboard_paginates_ticket_results(admin_client):
    for index in range(12):
        _create_as_admin(admin_client, f"Pagination test ticket {index:02d}")
    first = admin_client.get("/")
    second = admin_client.get("/?page=2")
    assert first.status_code == 200
    assert second.status_code == 200
    assert b"Page 1 of 2" in first.data
    assert b"Page 2 of 2" in second.data
    assert b"Pagination test ticket 11" in first.data
    assert b"Pagination test ticket 00" in second.data
    assert b"Pagination test ticket 11" not in second.data


def test_dashboard_pagination_preserves_search_and_status(admin_client):
    for index in range(12):
        _create_as_admin(admin_client, f"Network pagination record {index:02d}")
    _create_as_admin(admin_client, "Unrelated hardware record")
    response = admin_client.get("/?q=Network&status=Open&page=2")
    assert response.status_code == 200
    assert b"Page 2 of 2" in response.data
    assert b"Network pagination record 00" in response.data
    assert b"Unrelated hardware record" not in response.data


def test_support_agent_dashboard_metrics_only_count_visible_tickets(client, admin_client):
    assigned_id = _create_as_admin(admin_client, "Agent visible request")
    _create_as_admin(admin_client, "Admin only hidden request")
    admin_client.post(
        f"/tickets/{assigned_id}/update",
        data={"csrf_token": _csrf(admin_client), "status": "Open", "priority": "Normal", "assigned_to": str(_agent_id(admin_client))},
    )
    response = client.get("/")
    assert response.status_code == 200
    assert b"Agent visible request" in response.data
    assert b"Admin only hidden request" not in response.data
    assert b"<strong>1</strong>" in response.data


def test_invalid_dashboard_page_falls_back_to_first_page(admin_client):
    _create_as_admin(admin_client, "Page parameter validation")
    response = admin_client.get("/?page=not-a-number")
    assert response.status_code == 200
    assert b"Page 1" not in response.data
