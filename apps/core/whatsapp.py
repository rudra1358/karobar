"""Links that open WhatsApp with a message ready to send (D-017: no SMS in v1).

https://wa.me/<number>?text=<message> works on phones (opens the app) and computers
(opens WhatsApp Web). The number is digits only, with the country code: 919812300050.
"""

from urllib.parse import quote


def message_link(phone, text: str) -> str:
    """`phone` is a PhoneNumber (phonenumber_field)."""
    digits = phone.as_e164.lstrip("+")
    return f"https://wa.me/{digits}?text={quote(text)}"


def pick_link(text: str) -> str:
    """The same without a number: WhatsApp asks who to send the message to."""
    return f"https://wa.me/?text={quote(text)}"


def chat_link(phone) -> str:
    """Open a WhatsApp chat with this number, with nothing typed yet."""
    return f"https://wa.me/{phone.as_e164.lstrip('+')}"
