"""
conftest.py
Shared pytest fixtures.
"""

from pathlib import Path

import pytest


@pytest.fixture
def corpus() -> Path:
    """The miniature C corpus used by the extractor tests."""

    return Path(__file__).parent / "fixtures" / "corpus"
