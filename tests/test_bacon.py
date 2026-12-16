"""Tests for Bosch Bacon device identification and metadata parsing."""

from __future__ import annotations

import pytest

from custom_components.bosch_dry.bacon import is_dry_model, state_block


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
