"""Every test runs as a fresh install does: no clinic name, the default number prefix, no Google account."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def fresh_install_settings():
    from register import clinic

    clinic.configure({})
    yield
    clinic.configure({})
