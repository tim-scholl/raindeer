"""An `EmailAddress` never shows its value outside `.value` (ADR-0019)."""

import pytest
import structlog

from raindeer.notifications.address import EmailAddress

ADDRESS = "aino.testi@example.com"


def test_repr_and_str_hide_the_address() -> None:
    address = EmailAddress(ADDRESS)

    assert address.value == ADDRESS
    for shown in (
        repr(address),
        str(address),
        f"{address}",
        repr([address]),
        repr({"to": address}),
    ):
        assert ADDRESS not in shown
        assert "aino" not in shown


def test_a_structlog_event_with_an_address_hides_it() -> None:
    with structlog.testing.capture_logs() as logs:
        structlog.get_logger().info("email.sending", to=EmailAddress(ADDRESS))

    assert ADDRESS not in repr(logs)


def test_addresses_compare_by_value() -> None:
    assert EmailAddress(ADDRESS) == EmailAddress(ADDRESS)
    assert EmailAddress(ADDRESS) != EmailAddress("eero.testi@example.com")


@pytest.mark.parametrize(
    "value",
    [
        "",
        "no-at-sign",
        "two@@example.com",
        "@example.com",
        "aino@",
        "aino testi@example.com",
        "aino@example.com\r\nBcc: x@example.com",
        "aino@example.com\n",
        "a,b@example.com",
        "aino@example.com;eero@example.com",
        "Aino <aino@example.com>",
        "aino(comment)@example.com",
        '"aino"@example.com',
        "aino:x@example.com",
    ],
)
def test_malformed_addresses_are_refused_without_echoing_them(value: str) -> None:
    with pytest.raises(ValueError) as raised:
        EmailAddress(value)

    if value:
        assert value not in str(raised.value)
