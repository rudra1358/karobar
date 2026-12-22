"""Save a form only once, even when it is submitted twice (D-011).

How it works:
1. The form page includes a hidden random key (`OnceForm.form_key`).
2. The service calls `claim(business, key)` inside its transaction, before it changes
   anything. That inserts a SubmittedForm row; the key column is unique per business.
3. A second submit with the same key fails the unique constraint. `claim` turns that
   into `AlreadySaved`, the service's transaction rolls back, and the view shows
   "This was already saved" instead of adding stock a second time.

Two submits arriving at the same moment are safe too: PostgreSQL makes the second
insert wait until the first transaction ends, then fails it.
"""

import uuid

from django import forms
from django.db import IntegrityError, transaction
from django_scopes import scope

from .models import SubmittedForm


class AlreadySaved(Exception):
    """This form (by its key) has already been saved."""


def claim(business, key, by=None) -> None:
    """Record that the form with `key` is being saved. Call inside transaction.atomic.

    A key of None means "no protection" (services called from code and tests)."""
    if key is None:
        return
    try:
        # A savepoint: the failed insert must not spoil the caller's transaction.
        with transaction.atomic(), scope(business=business):
            SubmittedForm.objects.create(business=business, key=key, created_by=by)
    except IntegrityError as error:
        raise AlreadySaved from error


class OnceForm(forms.Form):
    """A form with a hidden one-time key. Each new (unbound) form gets a fresh key;
    the browser sends it back with the form, so a retry carries the same key."""

    form_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.initial.setdefault("form_key", uuid.uuid4())
