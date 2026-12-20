"""Fixtures shared by every test. pytest finds this file by its name."""

import pytest
from django.core.cache import cache

from apps.accounts.tests.factories import UserFactory
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member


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


@pytest.fixture
def business(db):
    return make_business()


@pytest.fixture
def owner(business):
    return make_member(business, SystemRole.OWNER).user


@pytest.fixture
def owner_client(client, owner):
    """A test browser signed in as the Owner of `business`."""
    client.force_login(owner)
    return client
