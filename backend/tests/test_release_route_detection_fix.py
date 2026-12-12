"""Regression: route presence follows both OpenAPI inventory and FastAPI routes."""
from fastapi import FastAPI

from app.release.service import _route_status


def test_full_openapi_route_inventory_reports_all_modules():
    # Simulate an application exposing the same documented routes as the live
    # backend while its route object inventory is not directly inspectable.
    class App:
        routes = []

        def openapi(self):
            return {"paths": {
                "/memory/conversations": {},
                "/repository/projects": {},
                "/files/projects": {},
                "/terminal/projects": {},
                "/sandbox/projects": {},
                "/agent/projects": {},
                "/autopilot/projects": {},
                "/builder/projects": {},
                "/repair/projects": {},
                "/context/projects": {},
                "/performance/health": {},
            }}

    rows = _route_status(App())
    assert len(rows) == 11
    assert all(row["registered"] for row in rows)


def test_no_false_positives_on_empty_app():
    assert not any(row["registered"] for row in _route_status(FastAPI()))


def test_fastapi_route_fallback_when_openapi_missing():
    class App:
        def openapi(self):
            raise ValueError("OpenAPI unavailable")

        routes = [type("Route", (), {"path": "/builder/projects"})()]

    rows = _route_status(App())
    assert {row["id"] for row in rows if row["registered"]} == {"builder"}
