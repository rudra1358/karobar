"""Test data builders (factory_boy). `UserFactory()` saves a valid user; override any field."""

import factory

from apps.accounts.models import User

TEST_PASSWORD = "plain-test-password-42"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    # +91 98 0000 0001, +91 98 0000 0002, ... (valid Indian mobile numbers, not real people)
    phone = factory.Sequence(lambda n: f"+9198{n + 1:08d}")
    full_name = factory.Faker("name", locale="en_IN")
    email = ""

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        # Go through the manager so the password is hashed and phone/email are normalised.
        password = kwargs.pop("password", TEST_PASSWORD)
        return model_class.objects.create_user(*args, password=password, **kwargs)


def give_two_factor(user):
    """Turn on 2FA for `user` with a confirmed authenticator device; returns the device."""
    from django_otp.plugins.otp_totp.models import TOTPDevice

    device = TOTPDevice.objects.create(user=user, name="Test phone", confirmed=True)
    user.two_factor_enabled = True
    user.save(update_fields=["two_factor_enabled"])
    return device


def current_code(device) -> str:
    """The 6-digit code the authenticator app would show right now."""
    from django_otp.oath import TOTP

    totp = TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    return f"{totp.token():06d}"


def sign_in_verified(client, user):
    """Sign `client` in as `user` with this session's 2FA code already typed
    (setting up 2FA first if needed). Used for operator staff in tests."""
    from django_otp import DEVICE_ID_SESSION_KEY
    from django_otp.plugins.otp_totp.models import TOTPDevice

    device = TOTPDevice.objects.filter(user=user, confirmed=True).first() or give_two_factor(user)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return client
