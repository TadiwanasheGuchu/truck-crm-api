# scripts/locustfile.py
"""Load test for the hot read paths (dispatch board + lists).

Usage:
    pip install locust
    locust -f scripts/locustfile.py --host http://localhost:8000 \
        -u 25 -r 5 --run-time 2m --headless

Set LOCUST_USERNAME / LOCUST_PASSWORD to an admin account on the target.
Target: p95 < 300 ms on list endpoints with ~10k trips seeded.
"""
import os

from locust import HttpUser, between, task


class Dispatcher(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        response = self.client.post(
            "/api/v1/auth/login",
            data={
                "username": os.environ.get("LOCUST_USERNAME", "admin1"),
                "password": os.environ.get("LOCUST_PASSWORD", "password123"),
            },
        )
        token = response.json()["access_token"]
        self.client.headers = {"Authorization": f"Bearer {token}"}

    @task(5)
    def dispatch_board(self):
        self.client.get("/api/v1/dispatch/board")

    @task(5)
    def trips_list(self):
        self.client.get("/api/v1/trips/?limit=50")

    @task(2)
    def invoices_list(self):
        self.client.get("/api/v1/invoices/?limit=50")

    @task(2)
    def dispatch_updates(self):
        self.client.get("/api/v1/dispatch/updates")

    @task(1)
    def dashboard(self):
        self.client.get("/api/v1/reports/dashboard")
