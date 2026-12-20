"""Test data for businesses. Names are fictional; GSTINs are synthetic (never real)."""

import factory

from apps.accounts.tests.factories import UserFactory
from apps.businesses import services
from apps.businesses.permissions import SystemRole


def make_business(name="Shree Ganesh Traders", **fields):
    """A business whose owner has been through first-login setup, so pages open
    directly. Pass setup_step="details" for one that hasn't (wizard tests)."""
    fields.setdefault("setup_step", "")
    return services.create_business(name=name, **fields)


def make_member(business, role_key=SystemRole.OWNER, user=None, **user_fields):
    """A user with an active membership in `business` with the given system role."""
    user = user or UserFactory(**user_fields)
    role = services.system_role(business, role_key)
    return services.add_member(business=business, user=user, role=role)


class BusinessFactory(factory.Factory):
    class Meta:
        model = dict  # built through the service, see _create

    name = factory.Sequence(lambda n: f"Test Traders {n}")

    @classmethod
    def _create(cls, model_class, **kwargs):
        return make_business(**kwargs)
