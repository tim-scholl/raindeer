"""Sending reminder email (ADR-0019): an `EmailSender` protocol, SMTP and an in-memory fake.

SMTP uses the standard library: `smtplib` in a worker thread, one connection per message (a
reminder job sends one). No TLS or authentication yet; both wait for a real provider (staging).

smtplib's errors can carry the recipient's address, so every failure becomes an
`EmailSendError` with a reason code only, raised outside the `except` block: the original error
is neither its cause nor its context, and a job's logged traceback can't hold the address.
"""

import asyncio
import smtplib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr
from types import TracebackType
from typing import Literal, Protocol, Self

from raindeer.config import Settings
from raindeer.notifications.address import EmailAddress

# `smtp_unavailable`: worth retrying (connection, timeout, 4xx). `smtp_rejected`: the server
# refused the message for good (5xx).
EmailSendReason = Literal["smtp_unavailable", "smtp_rejected"]

_TIMEOUT_SECONDS = 10.0


class EmailSendError(Exception):
    """Sending failed; `reason` says whether a retry can help. Never carries the address."""

    def __init__(self, reason: EmailSendReason) -> None:
        super().__init__(reason)
        self.reason: EmailSendReason = reason


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: EmailAddress
    subject: str
    body: str


class EmailSender(Protocol):
    async def send(self, email: OutgoingEmail) -> None:
        """Hands the message to the mail server; raises `EmailSendError`."""
        ...


class SmtpConnection(Protocol):
    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
        /,
    ) -> None: ...

    def send_message(self, msg: EmailMessage) -> object: ...


SmtpFactory = Callable[[str, int, float], SmtpConnection]


def _smtp(host: str, port: int, timeout: float) -> SmtpConnection:
    return smtplib.SMTP(host, port, timeout=timeout)


def _reason(error: Exception) -> EmailSendReason:
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in error.recipients.values()]
        return "smtp_rejected" if any(code >= 500 for code in codes) else "smtp_unavailable"
    if isinstance(error, smtplib.SMTPConnectError):
        return "smtp_unavailable"
    if isinstance(error, smtplib.SMTPNotSupportedError):
        # E.g. no SMTPUTF8 for a non-ASCII address: the same server will refuse it again.
        return "smtp_rejected"
    if isinstance(error, smtplib.SMTPResponseException) and error.smtp_code >= 500:
        return "smtp_rejected"
    return "smtp_unavailable"


class SmtpEmailSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        sender: str,
        timeout_seconds: float = _TIMEOUT_SECONDS,
        smtp_factory: SmtpFactory = _smtp,
    ) -> None:
        self.host = host
        self.port = port
        self.sender = sender
        self._timeout = timeout_seconds
        self._smtp = smtp_factory
        # Message-IDs name the sender's domain rather than this machine's host name.
        self._domain = parseaddr(sender)[1].rpartition("@")[2] or None

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(host=settings.smtp_host, port=settings.smtp_port, sender=settings.smtp_from)

    def _message(self, email: OutgoingEmail) -> EmailMessage:
        message = EmailMessage()
        message["From"] = self.sender
        # A structured address, so the value can't be parsed into a list of recipients.
        message["To"] = Address(addr_spec=email.to.value)
        message["Subject"] = email.subject
        message["Date"] = format_datetime(datetime.now(UTC))
        message["Message-ID"] = make_msgid(domain=self._domain)
        # RFC 3834: tells mail servers and clients not to auto-reply.
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(email.body, charset="utf-8")
        return message

    def _deliver(self, email: OutgoingEmail) -> None:
        reason: EmailSendReason | None = None
        try:
            # Built in the thread too: `make_msgid` may look up this host's name.
            message = self._message(email)
            with self._smtp(self.host, self.port, self._timeout) as connection:
                connection.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            reason = _reason(error)
        except Exception:
            # Anything else (an encoding error in the generator, say) may hold the address too.
            reason = "smtp_unavailable"
        if reason is not None:
            raise EmailSendError(reason)

    async def send(self, email: OutgoingEmail) -> None:
        await asyncio.to_thread(self._deliver, email)


@dataclass
class InMemoryEmailSender:
    """Records sent messages for tests; raises `fail_with` instead when it is set."""

    sent: list[OutgoingEmail] = field(default_factory=list)
    fail_with: EmailSendError | None = None

    async def send(self, email: OutgoingEmail) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(email)
