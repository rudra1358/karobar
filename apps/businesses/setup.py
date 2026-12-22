"""First-login setup for owners (brief Section 8.1), and the "Finish setting up" checklist.

The wizard has four steps, each skippable, with progress saved on the Business:

    details   business details and "Are you GST registered?"
    language  the language for WhatsApp messages and documents sent out, and the units
              the business uses
    items     add a few items by hand with how many are in stock, or import a file
    team      invite the team with links shared on WhatsApp

`Business.setup_step` is the next step to show, or "" once the owner has been through
the wizard (finished or chose "Do this later"). `Business.setup_done` lists the steps
they completed rather than skipped. After the wizard, Home shows a checklist of the
steps still to do, until they're all done or the owner hides it.

Units and items joined in Phase 3 (D-048). Owners who finished the wizard before then
see "Choose the language and units" and "Add your items" open on the checklist: the
language step counts as done only once "units" is in `setup_done` too, and the items
step once the business has an item, however it was added.
"""

from dataclasses import dataclass

from django.db import transaction
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django_scopes import scope

from .models import Business, Invite, Membership

DETAILS, LANGUAGE, ITEMS, TEAM = "details", "language", "items", "team"
STEPS = (DETAILS, LANGUAGE, ITEMS, TEAM)
UNITS = "units"  # not a step of its own: saved in setup_done with LANGUAGE

TITLES: dict[str, Promise] = {
    DETAILS: _("Business details"),
    LANGUAGE: _("Language and units"),
    ITEMS: _("Add your items"),
    TEAM: _("Invite your team"),
}
CHECKLIST_LABELS: dict[str, Promise] = {
    DETAILS: _("Add your business details and GST number"),
    LANGUAGE: _("Choose the language and the units you use"),
    ITEMS: _("Add the items you keep in stock"),
    TEAM: _("Invite the people who work with you"),
}


def wizard_due(business: Business) -> bool:
    return business.setup_step in STEPS


def current_step(business: Business, wanted: str = "") -> str:
    """The step to show: the one asked for (from the checklist), else the saved one."""
    if wanted in STEPS:
        return wanted
    return business.setup_step if business.setup_step in STEPS else DETAILS


def step_number(step: str) -> int:
    return STEPS.index(step) + 1


def _after(step: str) -> str:
    index = STEPS.index(step) + 1
    return STEPS[index] if index < len(STEPS) else ""


@transaction.atomic
def complete(business: Business, step: str, *, also: tuple[str, ...] = ()) -> Business:
    """The step was done: remember it (and `also`, like UNITS) and move the wizard on."""
    for done in (step, *also):
        if done not in business.setup_done:
            business.setup_done = [*business.setup_done, done]
    return _move_on(business, step)


@transaction.atomic
def skip(business: Business, step: str) -> Business:
    return _move_on(business, step)


@transaction.atomic
def later(business: Business) -> Business:
    """ "Do this later": leave the wizard; Home shows the checklist instead."""
    business.setup_step = ""
    business.save(update_fields=["setup_step"])
    return business


@transaction.atomic
def hide_checklist(business: Business) -> Business:
    business.setup_hidden = True
    business.save(update_fields=["setup_hidden"])
    return business


def _move_on(business: Business, step: str) -> Business:
    # Only move forward: finishing step 1 again from the checklist mustn't restart.
    if business.setup_step in STEPS and STEPS.index(step) >= STEPS.index(business.setup_step):
        business.setup_step = _after(step)
    business.save(update_fields=["setup_step", "setup_done"])
    return business


@dataclass(frozen=True)
class ChecklistItem:
    step: str
    label: str
    done: bool


def checklist(business: Business) -> list[ChecklistItem]:
    """Home's "Finish setting up" list, or [] when it shouldn't show."""
    if business.setup_hidden or wizard_due(business):
        return []
    done = set(business.setup_done)
    if UNITS not in done:
        done.discard(LANGUAGE)  # language chosen before units existed (or from Settings)
    if TEAM not in done and _has_team(business):
        done.add(TEAM)  # people joined or were invited from the Team page instead
    if ITEMS not in done and has_items(business):
        done.add(ITEMS)  # added from the Items page or an import instead
    if done >= set(STEPS):
        return []
    return [ChecklistItem(step, str(CHECKLIST_LABELS[step]), step in done) for step in STEPS]


def has_items(business: Business) -> bool:
    from apps.inventory.models import Item  # inventory builds on businesses, not the reverse

    with scope(business=business):
        return Item.objects.for_business(business).exists()


def _has_team(business: Business) -> bool:
    with scope(business=business):
        return (
            Invite.objects.for_business(business).exists()
            or Membership.objects.for_business(business).count() > 1
        )
