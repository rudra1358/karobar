"""`python manage.py export_translation_review` -> a CSV sheet for native-speaker review.

A management command is a Python class Django runs from the command line, with the
project's settings and database ready. Each file in <app>/management/commands/ becomes
a command with the file's name.

The sheet has one row per string and language: the English text, our draft, where the
string is used, and empty columns for the reviewer. It opens in Excel or Google Sheets
(UTF-8 with a BOM, so Gujarati and Hindi display correctly in Excel).
"""

import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

REVIEW_LANGUAGES = ("gu", "hi")
COLUMNS = (
    "language",
    "english",
    "draft",
    "context",
    "used_in",
    "reviewed_text",
    "reviewer_note",
)


class Command(BaseCommand):
    help = "Write a CSV of draft Gujarati and Hindi translations for native-speaker review."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="translation-review.csv",
            help="Where to write the CSV (default: translation-review.csv).",
        )

    def handle(self, *args, **options):
        import polib  # dev-only dependency: imported here so production never needs it

        rows = []
        for language in REVIEW_LANGUAGES:
            path = Path(settings.LOCALE_PATHS[0]) / language / "LC_MESSAGES" / "django.po"
            if not path.exists():
                self.stderr.write(f"Missing {path}; run makemessages first.")
                continue
            for entry in polib.pofile(str(path)):
                if entry.obsolete:
                    continue
                rows.append(
                    {
                        "language": language,
                        "english": entry.msgid,
                        "draft": entry.msgstr,
                        "context": " ".join(filter(None, [entry.msgctxt, entry.comment])),
                        "used_in": "; ".join(f"{file}:{line}" for file, line in entry.occurrences),
                        "reviewed_text": "",
                        "reviewer_note": "",
                    }
                )

        output = Path(options["output"])
        with output.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        self.stdout.write(self.style.SUCCESS(f"Wrote {len(rows)} rows to {output}"))
