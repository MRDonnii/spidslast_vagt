"""Shared pytest fixtures for Smart Spidslast- & Tarifvagt."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom_components during Home Assistant tests."""
    yield
