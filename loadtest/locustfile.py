"""Load test for the dashboard API (proves Lambda auto-scaling; also runs against localhost).

Signs in ONE test user through Amazon Cognito at start (locally: the Cognito stand-in), then every
simulated user hits the same authenticated endpoints the dashboard uses. The login settings are
read from the site's own /config.json, so the same file works locally and in the cloud.

  scripts/loadtest.sh                                         # local, against scripts/dev.sh
  scripts/loadtest.sh https://<id>.cloudfront.net 200 4       # cloud: 200 users, 4 minutes

Environment
  LOADTEST_EMAIL / LOADTEST_PASSWORD   a confirmed test account (scripts/dev.sh creates the default
                                       one locally; in the cloud scripts/loadtest.sh creates it)
"""
import os
import random

import requests
from locust import HttpUser, between, events, task

EMAIL = os.getenv("LOADTEST_EMAIL", "loadtest@example.com")
PASSWORD = os.getenv("LOADTEST_PASSWORD", "loadtest-password-123")
TOKEN = {"value": None, "years": [2024]}


@events.test_start.add_listener
def sign_in(environment, **_):
    host = environment.host.rstrip("/")
    cfg = requests.get(f"{host}/config.json", timeout=15).json()
    endpoint = cfg.get("endpoint") or f"https://cognito-idp.{cfg['region']}.amazonaws.com/"
    if endpoint.startswith("/"):
        endpoint = host + endpoint
    r = requests.post(endpoint, timeout=15, json={
        "ClientId": cfg["clientId"], "AuthFlow": "USER_PASSWORD_AUTH",
        "AuthParameters": {"USERNAME": EMAIL, "PASSWORD": PASSWORD}},
        headers={"Content-Type": "application/x-amz-json-1.1",
                 "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"})
    if r.status_code != 200:
        raise SystemExit(f"Load-test sign-in failed ({r.status_code}): {r.text[:200]}")
    TOKEN["value"] = r.json()["AuthenticationResult"]["IdToken"]
    meta = requests.get(f"{host}/api/meta", headers={"Authorization": f"Bearer {TOKEN['value']}"}, timeout=30)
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
