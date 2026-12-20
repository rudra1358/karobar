"""Checks shared by the browser tests."""

from axe_playwright_python.sync_playwright import Axe

_axe = Axe()

# Controls people tap. Inline text links inside sentences are exempt (WCAG 2.5.8).
TAP_TARGETS = ", ".join(
    [
        "button",
        "summary",
        ".button",
        ".top-nav a",
        ".bottom-bar a",
        ".link-list a",
        ".back-link",
        ".chip",
        ".checkbox label",
        "input:not([type=hidden])",
        "select",
        "textarea",
    ]
)


def horizontal_overflow(page) -> int:
    """Pixels the page is wider than the screen. 0 means no sideways scrolling."""
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def small_tap_targets(page, minimum: int = 44, small_button_minimum: int = 44) -> list[str]:
    """Visible controls smaller than 44 x 44 CSS pixels.

    DESIGN.md allows 40 px `.button--small` on desktop only (mouse, dense tables):
    desktop tests pass small_button_minimum=40. Checkboxes are exempt because their
    label is the target, and the label is checked.
    """
    return page.evaluate(
        """([selector, minimum, smallMinimum]) => [...document.querySelectorAll(selector)]
            .filter((el) => el.type !== "checkbox" && el.type !== "radio")
            .map((el) => [el, el.getBoundingClientRect(),
                          el.matches(".button--small") ? smallMinimum : minimum])
            .filter(([, r]) => r.width > 0 && r.height > 0)
            .filter(([, r, min]) => r.width < min || r.height < min)
            .map(([el, r]) => {
                const label = el.textContent.trim().slice(0, 30);
                const size = `${Math.round(r.width)}x${Math.round(r.height)}`;
                return `${el.tagName.toLowerCase()}.${el.className} "${label}" ${size}`;
            })""",
        [TAP_TARGETS, minimum, small_button_minimum],
    )


def accessibility_violations(page) -> list[str]:
    """axe-core findings, one line each: rule, impact and the first offending element."""
    response = _axe.run(page).response
    return [
        f"{v['id']} ({v['impact']}): {v['help']} -> {v['nodes'][0]['target']}"
        for v in response["violations"]
    ]
