"""Password hashing, the origin check and client addresses."""
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import security
from app.main import create_app


def test_passwords_are_argon2id_and_verified():
    stored = security.hash_password("correct horse")
    assert stored.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert security.verify_password(stored, "correct horse")
    assert not security.verify_password(stored, "correct horsf")
    assert not security.verify_password(None, "correct horse")
    assert not security.verify_password("not a hash", "correct horse")


def test_length_is_checked_before_hashing(monkeypatch):
    monkeypatch.setattr(security, "_with_slot", lambda *args: pytest.fail("hashed"))
    assert not security.verify_password(None, "x" * 7)
    assert not security.verify_password(None, "x" * 129)


def test_only_a_few_hashes_run_at_once(monkeypatch):
    running, most, lock = [0], [0], threading.Lock()

    def slow(password):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1

    threads = [threading.Thread(target=security._with_slot, args=(slow, "x")) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most[0] == 2


def test_waiting_too_long_for_a_slot_is_a_503(monkeypatch):
    monkeypatch.setattr(security, "hash_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(security, "HASH_WAIT", 0.01)
    security.hash_slots.acquire()
    with pytest.raises(HTTPException) as refused:
        security.hash_password("correct horse")
    assert refused.value.status_code == 503


@pytest.mark.parametrize("host, expected", [
    ("203.0.113.9", "203.0.113.9"),
    ("::ffff:203.0.113.9", "203.0.113.9"),
    ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
    ("testclient", "testclient"),
])
def test_client_addresses(host, expected):
    assert security.client_ip(SimpleNamespace(client=SimpleNamespace(host=host))) == expected


def probe(settings, base_url="https://testserver"):
    """The real app with one unsafe route that does nothing."""
    app = create_app(settings)
    app.post("/api/probe")(lambda: {"ok": True})
    app.get("/api/probe")(lambda: {"ok": True})
    return TestClient(app, base_url=base_url)


@pytest.mark.parametrize("headers, status", [
    ({}, 200),                                                      # no Origin, no cookie
    ({"Cookie": "a=b"}, 403),                                       # no Origin, but a cookie
    ({"Origin": "https://testserver"}, 200),
    ({"Origin": "https://testserver", "Cookie": "a=b"}, 200),
    ({"Origin": "HTTPS://TestServer"}, 200),
    ({"Origin": "https://evil.example"}, 403),
    ({"Origin": "http://testserver"}, 403),                         # other scheme
    ({"Origin": "https://testserver:8443"}, 403),
    ({"Origin": "https://testserver.evil.example"}, 403),
    ({"Origin": "null"}, 403),
    ({"Origin": ""}, 403),
])
def test_origin_of_unsafe_requests(settings, headers, status):
    with probe(settings) as client:
        response = client.post("/api/probe", headers=headers)
        assert response.status_code == status
        if status == 403:
            assert response.json()["detail"]
        assert client.get("/api/probe", headers=headers).status_code == 200


def test_origin_follows_the_host_header(settings):
    # Caddy passes Host through.
    with probe(settings, "http://localhost:8080") as client:
        ok = client.post("/api/probe", headers={"Origin": "http://localhost:8080"})
        other_port = client.post("/api/probe", headers={"Origin": "http://localhost"})
        assert (ok.status_code, other_port.status_code) == (200, 403)


def test_public_origin_replaces_the_host(settings):
    with probe(replace(settings, public_origin="https://games.example.com")) as client:
        ok = client.post("/api/probe", headers={"Origin": "https://games.example.com"})
        host = client.post("/api/probe", headers={"Origin": "https://testserver"})
        assert (ok.status_code, host.status_code) == (200, 403)


def test_unsafe_bodies_must_be_json(settings):
    with probe(settings) as client:
        form = client.post("/api/probe", data={"a": "b"})
        text = client.post("/api/probe", content=b"{}", headers={"Content-Type": "text/plain"})
        untyped = client.post("/api/probe", content=b"{}")
        streamed = client.post("/api/probe", content=iter([b"{}"]))
        assert [r.status_code for r in (form, text, untyped, streamed)] == [415] * 4
        typed = client.post("/api/probe", content=b"{}",
                            headers={"Content-Type": "Application/JSON; charset=utf-8"})
        assert typed.status_code == 200


def test_the_throttle_refills():
    now = [0.0]
    throttle = security.Throttle(limit=3, window=60, clock=lambda: now[0])
    assert [throttle.wait("a") for _ in range(4)] == [0, 0, 0, 20]
    assert throttle.wait("b") == 0
    now[0] = 19
    assert throttle.wait("a") == 1  # asking while refused costs nothing
    now[0] = 20
    assert [throttle.wait("a"), throttle.wait("a")] == [0, 20]
    now[0] = 1000
    assert [throttle.wait("a") for _ in range(4)] == [0, 0, 0, 20]


def test_the_throttle_remembers_a_bounded_number_of_addresses():
    throttle = security.Throttle(limit=1, window=60, max_keys=100)
    for n in range(1000):
        throttle.wait(n)
        throttle.wait("busy")
    assert len(throttle.buckets) == 100
    assert throttle.wait("busy") > 0  # one still in use is not forgotten


def test_the_throttle_is_thread_safe():
    throttle = security.Throttle(limit=500, window=60, clock=lambda: 0.0)
    allowed = []
    threads = [threading.Thread(target=lambda: allowed.extend(throttle.wait("a") for _ in range(100)))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert allowed.count(0) == 500 and len(allowed) == 800
