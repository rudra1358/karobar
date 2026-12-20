import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import Language, User

from .factories import TEST_PASSWORD, UserFactory

pytestmark = pytest.mark.django_db


def test_phone_is_stored_in_e164_form():
    user = User.objects.create_user("98765 43210", password=TEST_PASSWORD, full_name="Test")
    user.refresh_from_db()
    assert str(user.phone) == "+919876543210"


def test_invalid_phone_is_rejected():
    with pytest.raises(ValueError, match="valid mobile number"):
        User.objects.create_user("12345", password=TEST_PASSWORD, full_name="Test")


def test_same_phone_twice_is_rejected():
    UserFactory(phone="+919876543210")
    with pytest.raises(IntegrityError), transaction.atomic():
        UserFactory(phone="98765 43210")


def test_password_is_hashed_not_stored():
    user = UserFactory(password="a-good-long-password")
    assert user.password != "a-good-long-password"
    assert user.check_password("a-good-long-password")


def test_email_is_optional_and_many_users_can_have_none():
    UserFactory(email="")
    UserFactory(email="")
    assert User.objects.filter(email="").count() == 2


def test_email_is_lowercased_by_the_manager():
    user = UserFactory(email="Owner@Example.COM")
    assert user.email == "owner@example.com"


def test_email_uniqueness_ignores_case_even_when_saved_directly():
    UserFactory(email="owner@example.com")
    # Bypass the manager's lowercasing: the database constraint must still catch it.
    clash = User(phone="+919876500001", full_name="Clash", email="OWNER@example.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        clash.save()


def test_full_clean_reports_duplicate_email_in_plain_words():
    UserFactory(email="owner@example.com")
    clash = User(phone="+919876500002", full_name="Clash", email="Owner@Example.com")
    clash.set_unusable_password()
    with pytest.raises(ValidationError) as excinfo:
        clash.full_clean()
    assert "Someone already uses this email address." in str(excinfo.value)


def test_public_id_is_a_uuid7():
    user = UserFactory()
    assert isinstance(user.public_id, uuid.UUID)
    assert user.public_id.version == 7


def test_defaults():
    user = UserFactory()
    assert user.is_active
    assert not user.is_staff
    assert not user.is_superuser
    assert user.preferred_language == Language.ENGLISH


def test_create_superuser_sets_staff_flags():
    admin = User.objects.create_superuser("+919876500003", TEST_PASSWORD, full_name="Operator")
    assert admin.is_staff
    assert admin.is_superuser


def test_str_uses_the_name_not_the_phone():
    user = UserFactory(full_name="Meena Patel")
    assert str(user) == "Meena Patel"
