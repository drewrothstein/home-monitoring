"""Unit tests for the Span fetcher's token lookup."""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from home_monitor.fetcher import fetch_span_data

SERIAL = "nj-0000-00000"
OLD_HOST = "192.0.2.10"
NEW_HOST = "192.0.2.20"
SITE_CONFIG = {"span": {"panels": [{"host": NEW_HOST, "name": "Main Panel"}]}}


def _token(host):
    return {
        "panel_serial": SERIAL,
        "panel_host": host,
        "panel_name": "Main Panel",
        "token": "tok",
        "location_id": 1,
    }


@pytest.fixture
def span():
    """Patch the Span client and every database call used by fetch_span_data."""
    names = [
        "get_span_panel_token_by_host",
        "get_span_panel_token_by_serial",
        "update_span_panel_host",
        "insert_span_panel_reading",
        "insert_span_circuit_readings",
        "get_last_span_circuit_reading_time",
    ]
    patchers = {name: patch(f"home_monitor.fetcher.{name}") for name in names}
    patchers["client"] = patch("home_monitor.apis.span.SpanPanelClient")
    mocks = {name: patcher.start() for name, patcher in patchers.items()}
    now = datetime.now(timezone.utc)
    mocks["get_last_span_circuit_reading_time"].return_value = now
    mocks["client"].return_value.get_status.return_value = {"system": {"serial": SERIAL}}
    mocks["client"].return_value.fetch_current_data.return_value = {"timestamp": now}
    yield mocks
    patch.stopall()


def test_known_host_skips_serial_lookup(span):
    span["get_span_panel_token_by_host"].return_value = _token(NEW_HOST)
    fetch_span_data("FL", SITE_CONFIG, 1)
    span["get_span_panel_token_by_serial"].assert_not_called()
    span["update_span_panel_host"].assert_not_called()
    span["insert_span_panel_reading"].assert_called_once()


def test_moved_panel_reuses_token_and_saves_new_host(span):
    span["get_span_panel_token_by_host"].return_value = None
    span["get_span_panel_token_by_serial"].return_value = _token(OLD_HOST)
    fetch_span_data("FL", SITE_CONFIG, 1)
    span["get_span_panel_token_by_serial"].assert_called_once_with(SERIAL)
    span["update_span_panel_host"].assert_called_once_with(SERIAL, NEW_HOST)
    assert span["client"].call_args.kwargs["token"] == "tok"
    assert span["client"].call_args.kwargs["panel_host"] == NEW_HOST
    span["insert_span_panel_reading"].assert_called_once()


def test_unregistered_panel_is_skipped(span):
    span["get_span_panel_token_by_host"].return_value = None
    span["get_span_panel_token_by_serial"].return_value = None
    fetch_span_data("FL", SITE_CONFIG, 1)
    span["update_span_panel_host"].assert_not_called()
    span["insert_span_panel_reading"].assert_not_called()


def test_unreachable_panel_is_skipped(span):
    span["get_span_panel_token_by_host"].return_value = None
    span["client"].return_value.get_status.side_effect = ConnectionError("no route")
    fetch_span_data("FL", SITE_CONFIG, 1)
    span["get_span_panel_token_by_serial"].assert_not_called()
    span["insert_span_panel_reading"].assert_not_called()
