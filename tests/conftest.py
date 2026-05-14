"""
Shared pytest fixtures.

Prevents Firebase from initialising during tests by providing a session-scoped
patch of firebase_client.get_db.  Tests that need a mock db object patch
`services.<module>.db` (or `firebase_client.db`) individually via mocker.
"""
from unittest.mock import MagicMock
import pytest


@pytest.fixture(autouse=True, scope="session")
def _prevent_firebase_init():
    """Replace get_db with a stub for the entire test session."""
    import firebase_client
    original = firebase_client.get_db
    firebase_client.get_db = lambda: MagicMock()
    yield
    firebase_client.get_db = original
