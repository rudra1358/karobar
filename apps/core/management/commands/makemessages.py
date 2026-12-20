"""Django's makemessages, with two changes for this project.

1. No fuzzy matching. By default, gettext guesses a translation for a new string from
   a similar old one and marks it "fuzzy": "legal name" got the Gujarati for "full
   name", "address" the Gujarati for "email address". A wrong guess is worse than an
   empty string, because an empty one is easy to find. So every new string arrives empty.
2. Folders that never hold our strings are always skipped (.venv, docs, staticfiles, tools).

Run: docker compose run --rm web python manage.py makemessages -l gu -l hi
"""

from django.core.management.commands import makemessages

ALWAYS_IGNORE = [".venv", "docs", "staticfiles", "tools", "test-results"]


class Command(makemessages.Command):
    msgmerge_options = [*makemessages.Command.msgmerge_options, "--no-fuzzy-matching"]

    def handle(self, *args, **options):
        options["ignore_patterns"] = [*options.get("ignore_patterns", []), *ALWAYS_IGNORE]
        return super().handle(*args, **options)
