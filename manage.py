#!/usr/bin/env python
"""Django's command-line entry point: `python manage.py <command>`.

Examples: runserver, migrate, makemigrations, createsuperuser, shell, test commands.
It only sets which settings module to use, then hands over to Django.
"""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
