"""The SMTP sender: message headers, error mapping without the address, and the in-memory fake.

The Mailpit test (marker `mailpit`) sends through the real SMTP server and reads the message
back from Mailpit's API; it runs locally after `just up` and in CI against the service container.
"""

import logging
import smtplib
import traceback
from email.message import EmailMessage
from typing import Any, Self

import httpx
import pytest

from raindeer.config import Settings
from raindeer.domain.ids import new_id
from raindeer.notifications.address import EmailAddress
from raindeer.notifications.email import (
    EmailSendError,
    InMemoryEmailSender,
    OutgoingEmail,
    SmtpEmailSender,
)

UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
ADDRESS = "test.recipient@example.com"


def _email(subject: str = "TEST Muistutus") -> OutgoingEmail:
    return OutgoingEmail(to=EmailAddress(ADDRESS), subject=subject, body="TEST body\n")


class _RecordingSmtp:
    """Stands in for `smtplib.SMTP`: records the call, or raises the error it was given."""

    sent: list[EmailMessage]
    error: Exception | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port, self.timeout = host, port, timeout

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def send_message(self, message: EmailMessage) -> Any:
        if type(self).error is not None:
            raise type(self).error
        type(self).sent.append(message)
        return {}


def _smtp_class(error: Exception | None = None) -> type[_RecordingSmtp]:
    return type("Smtp", (_RecordingSmtp,), {"sent": [], "error": error})


def _sender(smtp: type[_RecordingSmtp]) -> SmtpEmailSender:
    return SmtpEmailSender(
        host="smtp.test",
        port=2525,
        sender="rAIndeer <noreply@raindeer.invalid>",
        smtp_factory=smtp,
    )


async def test_the_message_has_plain_text_and_automatic_headers() -> None:
    smtp = _smtp_class()

    await _sender(smtp).send(_email())

    [message] = smtp.sent
    assert message["To"] == ADDRESS
    assert [a.addr_spec for a in message["To"].addresses] == [ADDRESS]
    assert message["From"] == "rAIndeer <noreply@raindeer.invalid>"
    assert message["Subject"] == "TEST Muistutus"
    assert message["Auto-Submitted"] == "auto-generated"
    assert message["Message-ID"].endswith("@raindeer.invalid>")
    assert message["Date"]
    assert message.get_content_type() == "text/plain"
    assert message.get_content_charset() == "utf-8"
    assert message.get_content() == "TEST body\n"


async def test_non_ascii_text_is_encoded() -> None:
    smtp = _smtp_class()
    email = OutgoingEmail(
        to=EmailAddress(ADDRESS), subject="Määräaika lähestyy", body="Hei ä ö å\n"
    )

    await _sender(smtp).send(email)

    [message] = smtp.sent
    assert message["Subject"] == "Määräaika lähestyy"
    assert message.get_content() == "Hei ä ö å\n"


def test_from_settings_uses_the_smtp_settings() -> None:
    settings = Settings(
        database_url=UNUSED_DATABASE_URL,
        smtp_host="mail.test",
        smtp_port=2525,
        smtp_from="Reminders <reminders@raindeer.invalid>",
    )

    sender = SmtpEmailSender.from_settings(settings)

    assert (sender.host, sender.port, sender.sender) == (
        "mail.test",
        2525,
        "Reminders <reminders@raindeer.invalid>",
    )


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ConnectionRefusedError(61, "Connection refused"), "smtp_unavailable"),
        (TimeoutError("timed out"), "smtp_unavailable"),
        (smtplib.SMTPServerDisconnected("Connection unexpectedly closed"), "smtp_unavailable"),
        (smtplib.SMTPConnectError(554, b"no service"), "smtp_unavailable"),
        (smtplib.SMTPResponseException(451, b"try again later"), "smtp_unavailable"),
        (smtplib.SMTPDataError(552, b"message too big"), "smtp_rejected"),
        (
            smtplib.SMTPSenderRefused(553, b"bad sender", "noreply@raindeer.invalid"),
            "smtp_rejected",
        ),
        (
            smtplib.SMTPRecipientsRefused({ADDRESS: (550, f"<{ADDRESS}> unknown".encode())}),
            "smtp_rejected",
        ),
        (
            smtplib.SMTPRecipientsRefused({ADDRESS: (450, f"<{ADDRESS}> greylisted".encode())}),
            "smtp_unavailable",
        ),
        (smtplib.SMTPNotSupportedError("SMTPUTF8 not supported"), "smtp_rejected"),
        (UnicodeEncodeError("ascii", ADDRESS, 0, 1, "not ascii"), "smtp_unavailable"),
        (ValueError(f"bad header {ADDRESS}"), "smtp_unavailable"),
    ],
)
async def test_smtp_errors_map_to_reason_codes_without_the_address(
    error: Exception, reason: str
) -> None:
    with pytest.raises(EmailSendError) as raised:
        await _sender(_smtp_class(error)).send(_email())

    assert raised.value.reason == reason
    # The original error carries the address; it must not travel with the job's traceback.
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    shown = "".join(traceback.format_exception(raised.value))
    assert ADDRESS not in shown


async def test_the_in_memory_sender_records_or_fails() -> None:
    sender = InMemoryEmailSender()
    await sender.send(_email())
    assert [email.subject for email in sender.sent] == ["TEST Muistutus"]

    sender.fail_with = EmailSendError("smtp_unavailable")
    with pytest.raises(EmailSendError):
        await sender.send(_email("second"))
    assert len(sender.sent) == 1


@pytest.mark.mailpit
async def test_an_email_sent_over_smtp_arrives_in_mailpit(
    mailpit: str, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    marker = new_id().hex
    # Pinned, like the Mailpit URL in the fixture, rather than read from infra/compose/.env.
    sender = SmtpEmailSender(
        host="localhost", port=1025, sender="rAIndeer <noreply@raindeer.invalid>"
    )
    email = OutgoingEmail(
        to=EmailAddress(ADDRESS),
        subject=f"TEST rAIndeer {marker}",
        body=f"TEST Määräaika {marker}\n",
    )

    with caplog.at_level(logging.DEBUG):
        await sender.send(email)

    async with httpx.AsyncClient(base_url=mailpit, timeout=5) as client:
        found = (await client.get("/api/v1/search", params={"query": marker})).json()
        ids = [message["ID"] for message in found["messages"]]
        try:
            assert len(ids) == 1
            message = (await client.get(f"/api/v1/message/{ids[0]}")).json()
            assert [to["Address"] for to in message["To"]] == [ADDRESS]
            assert message["From"]["Address"] == "noreply@raindeer.invalid"
            assert message["Subject"] == f"TEST rAIndeer {marker}"
            assert message["Text"].strip() == f"TEST Määräaika {marker}"
        finally:
            await client.request("DELETE", "/api/v1/messages", json={"IDs": ids})

    captured = capsys.readouterr()
    assert ADDRESS not in caplog.text + captured.out + captured.err
