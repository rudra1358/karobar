"""Links with a secret in the address never reach the log in full."""

import logging

import pytest

from apps.core.request_id import HideLinkTokensFilter


@pytest.mark.parametrize(
    ("path", "logged"),
    [
        ("/p/0193abc.s3cr3t-x_y/", "/p/[hidden]/"),
        ("/invite/s3cr3t/", "/invite/[hidden]/"),
        ("/sign-in/new-password/MQ/s3cr3t/", "/sign-in/new-password/MQ/[hidden]/"),
        ("/items/0193abc/", "/items/0193abc/"),
        ("/stop/abc/", "/stop/abc/"),
    ],
)
def test_tokens_are_cut_out_of_log_lines(path, logged):
    record = logging.LogRecord("django.request", 30, "", 0, "Not Found: %s", (path,), None)
    assert HideLinkTokensFilter().filter(record)
    assert record.getMessage() == f"Not Found: {logged}"


def test_every_log_line_goes_through_the_filter(settings):
    assert "hide_tokens" in settings.LOGGING["handlers"]["console"]["filters"]
