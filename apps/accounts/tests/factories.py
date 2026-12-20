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
