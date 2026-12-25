from urllib.parse import parse_qs, urlsplit

import pytest
from ronovo_portfolio_auth import portfolio_sso

from esoteric_chat.server import create_app


@pytest.fixture
def issue(monkeypatch):
    key, public_key = portfolio_sso.new_key_pair()
    monkeypatch.setenv("PORTFOLIO_SSO_URL", "http://portfolio.test")
    monkeypatch.setenv("PORTFOLIO_SSO_PUBLIC_KEY", public_key)

    def issue(state, aud="esoteric-chat", sub="1", name="ronovo", expires_in=300):
        return portfolio_sso.issue(key, aud, sub, name, state, expires_in)
    return issue


def start_login(client):
    res = client.get("/sso/login")
    assert res.status_code == 302
    query = parse_qs(urlsplit(res.location).query)
    assert query["app"] == ["esoteric-chat"]
    assert query["return"] == ["http://localhost/sso/callback"]
    return query["state"][0]


def test_portfolio_login_is_off_without_config(monkeypatch):
    monkeypatch.delenv("PORTFOLIO_SSO_URL", raising=False)
    monkeypatch.delenv("PORTFOLIO_SSO_PUBLIC_KEY", raising=False)
    client = create_app().test_client()
    assert b"Log in with portfolio account" not in client.get("/").data
    assert client.get("/sso/login").status_code == 404


def test_portfolio_login_and_logout(issue):
    client = create_app().test_client()
    assert b"Log in with portfolio account" in client.get("/").data
    state = start_login(client)
    res = client.post("/sso/callback", data={"state": state, "token": issue(state, sub="7")})
    assert res.status_code == 302
    assert res.location == "/"
    with client.session_transaction() as sess:
        assert sess["portfolio_sub"] == "7"
        assert sess["portfolio_user"] == "ronovo"
    assert b"Logged in as ronovo" in client.get("/").data
    client.post("/logout")
    assert b"Logged in as" not in client.get("/").data


def test_portfolio_login_with_an_empty_name_counts_as_logged_in(issue):
    client = create_app().test_client()
    state = start_login(client)
    client.post("/sso/callback", data={"state": state, "token": issue(state, name="")})
    page = client.get("/").data
    assert b"Logged in as" in page
    assert b"Log in with portfolio account" not in page


EXPIRED = b"Your portfolio login expired. Try again."
INVALID = b"That portfolio login didn&#39;t check out. Try again."


@pytest.mark.parametrize("bad, message", [
    ({"state": "wrong"}, EXPIRED),
    ({"aud": "casino"}, INVALID),
    ({"expires_in": -10}, INVALID),
])
def test_portfolio_login_rejects_bad_callbacks(issue, bad, message):
    client = create_app().test_client()
    state = start_login(client)
    token = issue(state, aud=bad.get("aud", "esoteric-chat"), expires_in=bad.get("expires_in", 300))
    res = client.post("/sso/callback", data={"state": bad.get("state", state), "token": token})
    assert res.status_code == 302
    assert res.location == "/"
    page = client.get("/").data
    assert message in page
    assert b"Logged in as" not in page
    assert message not in client.get("/").data


def test_portfolio_callback_without_a_login_in_progress(issue):
    client = create_app().test_client()
    res = client.post("/sso/callback", data={"state": "anything", "token": issue("anything")})
    assert res.status_code == 302
    assert res.location == "/"
    assert EXPIRED in client.get("/").data
