import re

import pytest

from app import create_app

ANSWER = (
    "The situation was a 12 percent drop in weekly active users. My task was to "
    "find the cause. First I checked data quality and whether a release broke "
    "tracking, then I segmented by platform and cohort and compared with prior "
    "weeks. For example Android fell 30 percent. The result was a broken event; "
    "we shipped a fix and it recovered."
)


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "test.db"), "SECRET_KEY": "test",
                      "TESTING": True})
    return app.test_client()


def csrf(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, email="demo@example.com", password="demo1234"):
    return client.post("/login", data={
        "email": email, "password": password, "csrf_token": csrf(client)})


def signup(client, email="new@example.com", password="password123"):
    return client.post("/signup", data={
        "email": email, "password": password, "csrf_token": csrf(client, "/signup")})


def start_session(client, role="Data Analyst", difficulty="any", count="3"):
    token = csrf(client, "/practice")
    resp = client.post("/practice", data={
        "role": role, "difficulty": difficulty, "count": count, "csrf_token": token})
    assert resp.status_code == 302
    return int(resp.headers["Location"].rstrip("/").split("/")[-1])


def answer_current(client, session_id, position, text=ANSWER):
    token = csrf(client, f"/practice/{session_id}")
    return client.post(f"/practice/{session_id}/answer", data={
        "answer": text, "position": str(position), "seconds": "80",
        "csrf_token": token})


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"ok": True}


def test_dashboard_requires_login(client):
    resp = client.get("/")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]


def test_demo_login_and_seeded_dashboard(client):
    assert login(client).status_code == 302
    html = client.get("/").get_data(as_text=True)
    assert "completed sessions" in html
    assert "Score trend" in html  # seeded demo sessions draw the SVG
    assert "Data Analyst" in html and "ML Engineer" in html


def test_wrong_password_rejected(client):
    resp = login(client, password="wrong-password")
    assert resp.status_code == 200
    assert "did not match" in resp.get_data(as_text=True)


def test_signup_then_dashboard_empty_state(client):
    assert signup(client).status_code == 302
    html = client.get("/").get_data(as_text=True)
    assert "No completed sessions yet" in html


def test_signup_validation(client):
    resp = signup(client, email="not-an-email")
    assert "valid email" in resp.get_data(as_text=True)
    resp = signup(client, password="short")
    assert "at least 8" in resp.get_data(as_text=True)
    resp = signup(client, email="demo@example.com")
    assert "already has an account" in resp.get_data(as_text=True)


def test_csrf_required_on_posts(client):
    assert client.post("/login", data={"email": "demo@example.com",
                                       "password": "demo1234"}).status_code == 400
    login(client)
    assert client.post("/practice", data={"role": "Data Analyst"}).status_code == 400
    assert client.post("/logout").status_code == 400


def test_full_practice_flow(client):
    login(client)
    session_id = start_session(client)
    page = client.get(f"/practice/{session_id}").get_data(as_text=True)
    assert "question 1 of 3" in page and 'id="timer"' in page
    for position in range(3):
        resp = answer_current(client, session_id, position)
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert "Rubric score" in html and "not an AI" in html
        assert "Keywords" in html
    summary = client.get(f"/practice/{session_id}/summary").get_data(as_text=True)
    assert "average score" in summary and "weakest dimension" in summary
    # Finished sessions route back to the summary.
    resp = client.get(f"/practice/{session_id}")
    assert resp.status_code == 302 and "summary" in resp.headers["Location"]


def test_short_answer_rejected(client):
    login(client)
    session_id = start_session(client)
    resp = answer_current(client, session_id, 0, text="Dunno.")
    assert resp.status_code == 302  # back to the question with a flash


def test_double_submit_does_not_double_count(client):
    login(client)
    session_id = start_session(client)
    answer_current(client, session_id, 0)
    resp = answer_current(client, session_id, 0)  # stale position
    assert resp.status_code == 302
    summary = client.get(f"/practice/{session_id}/summary").get_data(as_text=True)
    assert "1 of 3 answered" in summary


def test_invalid_setup_rejected(client):
    login(client)
    token = csrf(client, "/practice")
    resp = client.post("/practice", data={
        "role": "Wizard", "difficulty": "any", "count": "3", "csrf_token": token})
    assert resp.status_code == 200
    assert "Pick a role" in resp.get_data(as_text=True)


def test_per_user_isolation(client):
    login(client)
    session_id = start_session(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    signup(client, email="other@example.com")
    assert client.get(f"/practice/{session_id}").status_code == 404
    assert client.get(f"/practice/{session_id}/summary").status_code == 404
    token = csrf(client, "/history")
    assert client.post(f"/sessions/{session_id}/delete",
                       data={"csrf_token": token}).status_code == 404


def test_history_and_delete(client):
    login(client)
    html = client.get("/history").get_data(as_text=True)
    assert "Data Analyst" in html  # seeded session
    session_id = start_session(client)
    token = csrf(client, "/history")
    resp = client.post(f"/sessions/{session_id}/delete", data={"csrf_token": token})
    assert resp.status_code == 302
    assert client.get(f"/practice/{session_id}").status_code == 404


def test_difficulty_filter_session(client):
    login(client)
    session_id = start_session(client, role="Software Engineer", difficulty="easy", count="3")
    page = client.get(f"/practice/{session_id}").get_data(as_text=True)
    assert "easy" in page
