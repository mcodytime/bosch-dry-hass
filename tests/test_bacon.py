"""Tests for Bosch Bacon device identification and metadata parsing."""

from __future__ import annotations

import pytest

from custom_components.bosch_dry.bacon import (
    device_serials,
    is_dry_model,
    reported_fields,
    state_block,
)


@pytest.mark.parametrize(
    "model",
    [
        "dry_6000i",
        "dry_6000i_v2",
        "dry_8000i",
        "dry_8000i_v1",
        "dry_8000i_v2",
    ],
)
def test_supported_dry_models_are_identified(model: str) -> None:
    """Recognize supported model names and their versioned identifiers."""
    assert is_dry_model({"appliance": {"type": model}})


@pytest.mark.parametrize(
    "info",
    [
        None,
        "invalid",
        {},
        {"appliance": None},
        {"appliance": "invalid"},
        {"appliance": {"type": "dry_6000ix"}},
        {"appliance": {"type": "dry_7000i"}},
        {"appliance": {"type": "climate_6000i"}},
        {"appliance": {"type": ""}},
        {"appliance": {"type": 6000}},
    ],
)
def test_other_or_incomplete_models_are_ignored(info: object) -> None:
    """Reject non-dry products, near matches, and malformed identity data."""
    assert not is_dry_model(info)


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        (
            {"shadows": {"state": {"humiditySetpoint": {"min": 40}}}},
            {"humiditySetpoint": {"min": 40}},
        ),
        ({"shadows": {"state": None}}, {}),
        ({"shadows": None}, {}),
        ({"other": {"state": {"humiditySetpoint": {}}}}, {}),
        (None, {}),
        ([], {}),
    ],
)
def test_state_block_returns_only_valid_writable_metadata(
    metadata: object, expected: dict[str, object]
) -> None:
    """Read capability metadata safely from Bosch's nested topics payload."""
    assert state_block(metadata) == expected


def test_device_serials_only_accept_literal_topic_levels() -> None:
    """Reject malformed discovery entries without breaking valid devices."""
    devices = [
        {"deviceType": "bacon_rac", "deviceId": value}
        for value in ("DRY-1", "DRY-1", "bad/id", "+", "#", " ", "bad\x00", None)
    ]
    assert device_serials([None, {}, *devices]) == {"DRY-1"}
    assert device_serials(None) == set()


def test_shadow_discards_unrelated_fields_and_invalid_values() -> None:
    """Never retain unrelated account data or replace valid flags with objects."""
    assert reported_fields(
        {"powerEnabled": False, "humiditySetpoint": 55},
        {
            "powerEnabled": {"unexpected": True},
            "humiditySetpoint": float("nan"),
            "customTitle": "  Keller  ",
            "schedules": ["private"],
            "opMode": "unsupported",
            "displayEnabled": True,
        },
    ) == {
        "powerEnabled": False,
        "humiditySetpoint": 55,
        "customTitle": "Keller",
        "displayEnabled": True,
    }


def test_timer_accepts_zero_and_preserves_partial_updates() -> None:
    """Handle confirmed timer values without treating zero as missing."""
    key = "laundryModeTimestamp"
    assert reported_fields({}, {key: 0}) == {key: 0}
    assert (
        reported_fields({key: 1800000000}, {"displayEnabled": False})[key] == 1800000000
    )
    for invalid in [True, -1, 2**32, None, "1800000000"]:
        assert key not in reported_fields({key: 0}, {key: invalid})
