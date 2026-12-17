"""End-to-end smoke test for a deployed interview-coach.

Usage: python3 deploy/smoke-test.py [base_url]   (default http://127.0.0.1:5006)
Checks health, demo login, dashboard, and the practice setup page.
"""

import http.cookiejar
import re
import sys
import urllib.parse
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5006").rstrip("/")
opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(path):
    with opener.open(BASE + path, timeout=10) as resp:
        return resp.status, resp.read().decode()


def csrf(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


status, body = get("/healthz")
assert status == 200 and '"ok"' in body, body
print("healthz ok")

status, body = get("/login")
assert status == 200 and "Demo account" in body
data = urllib.parse.urlencode({
    "email": "demo@example.com", "password": "demo1234",
    "csrf_token": csrf(body),
}).encode()
with opener.open(BASE + "/login", data=data, timeout=10) as resp:
    dashboard = resp.read().decode()
assert "completed sessions" in dashboard and "Score trend" in dashboard
print("demo login + dashboard ok")

status, body = get("/practice")
assert status == 200 and "Set up a session" in body
status, body = get("/history")
assert status == 200 and "History" in body
print("practice + history ok")
print("SMOKE OK")
