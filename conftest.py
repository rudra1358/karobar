"""Fixtures shared by every test. pytest finds this file by its name."""

import pytest
from django.core.cache import cache

from apps.accounts.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _empty_cache():
    """Each test starts with no rate-limit counts left over from another test."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def user(db):
    return UserFactory()


@pytest.fixture
def user_client(client, user):
    """A test browser signed in as `user` (no business yet)."""
    client.force_login(user)
    return client
