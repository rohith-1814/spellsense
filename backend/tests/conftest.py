import pytest

from app.main import _rate_lock, _rate_windows


@pytest.fixture(autouse=True)
def reset_in_memory_rate_limits():
    with _rate_lock:
        _rate_windows.clear()
