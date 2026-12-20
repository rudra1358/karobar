"""Turn off someone's two-factor sign-in when they've lost their phone and their codes.

    docker compose exec web python manage.py reset_2fa "+91 98765 43210"

Only someone with shell access to the server can run this. Check who is asking first
(call them on the number on their account). It signs them out everywhere; they sign in
with their password and set 2FA up again (staff must).
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from apps.accounts import two_factor
from apps.accounts.backends import find_user
from apps.accounts.identifiers import normalise_login

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Turn off two-factor sign-in for one person (by mobile number or email)."

    def add_arguments(self, parser):
        parser.add_argument("login", help="Their mobile number or email")

    def handle(self, *args, login, **options):
        user = find_user(normalise_login(login))
        if user is None:
            raise CommandError("No account has that mobile number or email.")
        two_factor.turn_off(user)
        # The log names the account by its public ID only, never the number (Section 19).
        log.warning("Two-factor sign-in reset for user %s", user.public_id)
        self.stdout.write(
            self.style.SUCCESS(
                f"Two-factor sign-in is off for {user.full_name}. They were signed out "
                "everywhere and can set it up again after signing in."
            )
        )
