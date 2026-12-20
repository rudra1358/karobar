"""Business pages in a real browser: three languages, phone and desktop."""

import pytest

from .conftest import LANGUAGES, SCREENSHOTS, VIEWPORTS
from .helpers import accessibility_violations, horizontal_overflow, small_tap_targets

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_activity_log(open_page, owner_cookies, lang, viewport):
    opened = open_page("/activity/", lang=lang, viewport=viewport, cookies=owner_cookies)
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"activity-{lang}-{viewport}.png", full_page=True)
    assert opened.status == 200
    assert horizontal_overflow(page) == 0
    assert small_tap_targets(page) == []
    assert accessibility_violations(page) == []
    assert opened.problems == []
