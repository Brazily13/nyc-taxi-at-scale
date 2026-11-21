"""Load test for the dashboard API (proves Cloud Run auto-scaling; also runs against localhost).

Signs in ONE test user (Firebase Auth / emulator) at start, then every simulated user hits the
same authenticated endpoints the dashboard uses.

  scripts/loadtest.sh                                  # local, against scripts/dev.sh
  scripts/loadtest.sh https://<site>.web.app 200 4     # cloud: 200 users, 4 minutes

Environment
  LOADTEST_EMAIL / LOADTEST_PASSWORD   test account (created automatically if sign-up is allowed)
  FIREBASE_API_KEY                     web API key (local emulator: demo-key)
  FIREBASE_AUTH_URL                    local: http://127.0.0.1:9099/identitytoolkit.googleapis.com
"""
import os
import random

import requests
from locust import HttpUser, between, events, task

EMAIL = os.getenv("LOADTEST_EMAIL", "loadtest@example.com")
PASSWORD = os.getenv("LOADTEST_PASSWORD", "loadtest-password-123")
API_KEY = os.getenv("FIREBASE_API_KEY", "demo-key")
AUTH_URL = os.getenv("FIREBASE_AUTH_URL", "https://identitytoolkit.googleapis.com")
TOKEN = {"value": None, "years": [2024]}


@events.test_start.add_listener
def sign_in(environment, **_):
    body = {"email": EMAIL, "password": PASSWORD, "returnSecureToken": True}
    r = requests.post(f"{AUTH_URL}/v1/accounts:signInWithPassword?key={API_KEY}", json=body, timeout=15)
    if r.status_code != 200:   # first run: create the test account
        r = requests.post(f"{AUTH_URL}/v1/accounts:signUp?key={API_KEY}", json=body, timeout=15)
    r.raise_for_status()
    TOKEN["value"] = r.json()["idToken"]
    meta = requests.get(f"{environment.host}/api/meta",
                        headers={"Authorization": f"Bearer {TOKEN['value']}"}, timeout=30)
    if meta.ok:
        TOKEN["years"] = meta.json()["years"]


class DashboardUser(HttpUser):
    wait_time = between(0.5, 2)

    def _get(self, path, name=None):
        self.client.get(path, headers={"Authorization": f"Bearer {TOKEN['value']}"}, name=name or path)

    def _year(self):
        return random.choice(TOKEN["years"])

    @task(3)
    def overview(self):
        self._get("/api/meta")
        self._get("/api/monthly")

    @task(2)
    def heatmap(self):
        self._get(f"/api/heatmap?year={self._year()}", name="/api/heatmap")

    @task(2)
    def zones(self):
        self._get(f"/api/zones?year={self._year()}&limit=20", name="/api/zones")

    @task(1)
    def money(self):
        self._get(f"/api/money?year={self._year()}", name="/api/money")

    @task(1)
    def congestion(self):
        self._get(f"/api/congestion?year={self._year()}", name="/api/congestion")

    @task(1)
    def quality(self):
        self._get("/api/quality")
