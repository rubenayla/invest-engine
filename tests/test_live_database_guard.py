"""The test suite must not be able to write to the live database."""

import os

import psycopg2
import pytest

from invest.data.db import get_connection, get_db_url


@pytest.mark.skipif(bool(os.environ.get('TEST_DB_URL')), reason='A disposable test database is configured')
def test_tests_cannot_reach_the_configured_database():
    assert get_db_url().endswith('/no_live_database')
    with pytest.raises(psycopg2.OperationalError):
        get_connection()
