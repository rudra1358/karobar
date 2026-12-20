import csv

import pytest
from django.conf import settings
from django.core.management import call_command
from django.urls import reverse
from django.utils import translation
from django.utils.translation import get_language_info

from apps.accounts.models import Language

pytestmark = pytest.mark.django_db


def test_settings_languages_match_the_user_language_choices():
    assert [code for code, _ in settings.LANGUAGES] == list(Language.values)


def test_gujarati_is_known_to_django():
    # Django has no "gu" locale of its own; base.py adds it to LANG_INFO.
    assert get_language_info("gu")["name_local"] == "ગુજરાતી"


@pytest.mark.parametrize(
    ("code", "home"),
    [("en", "Home"), ("gu", "હોમ"), ("hi", "होम")],
)
def test_translations_are_compiled_and_used(code, home):
    with translation.override(code):
        assert translation.gettext("Home") == home


def test_language_switch_sets_cookie_and_returns_to_the_page(client):
    response = client.post(reverse("set_language"), {"language": "gu", "next": "/more/"})
    assert response.status_code == 302
    assert response["Location"] == "/more/"
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "gu"


def test_page_renders_in_the_chosen_language(owner_client):
    owner_client.cookies[settings.LANGUAGE_COOKIE_NAME] = "hi"
    html = owner_client.get(reverse("core:home")).content.decode()
    assert '<html lang="hi"' in html
    assert "होम" in html


def test_browser_language_is_used_when_no_choice_was_made(client):
    html = client.get(
        reverse("accounts:login"), HTTP_ACCEPT_LANGUAGE="gu-IN,gu;q=0.9"
    ).content.decode()
    assert '<html lang="gu"' in html


def test_switch_rejects_unsafe_next_url(client):
    response = client.post(
        reverse("set_language"), {"language": "gu", "next": "https://evil.example/"}
    )
    assert response["Location"] == "/"


@pytest.mark.parametrize("page_language", ["en", "gu", "hi"])
def test_language_names_are_shown_in_their_own_script(owner_client, page_language):
    owner_client.cookies[settings.LANGUAGE_COOKIE_NAME] = page_language
    html = owner_client.get(reverse("core:more")).content.decode()
    for code, name in settings.LANGUAGES:
        assert f'lang="{code}"' in html
        assert f"<span>{name}</span>" in html
    assert "अंग्रेज़ी" not in html


def test_export_translation_review_writes_a_csv(tmp_path):
    output = tmp_path / "review.csv"
    call_command("export_translation_review", output=str(output))
    with output.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    home_gu = next(r for r in rows if r["language"] == "gu" and r["english"] == "Home")
    assert home_gu["draft"] == "હોમ"
    assert home_gu["reviewed_text"] == ""
