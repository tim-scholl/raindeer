"""An email address that never shows itself in a repr, a log line or a traceback (ADR-0019).

The address is read from Keycloak for one send and lives only in memory; `.value` is read by the
SMTP sender alone. Equality compares the value, so tests can match addresses.
"""

from dataclasses import dataclass, field

_REDACTED = "EmailAddress(<redacted>)"
# Characters that would make a header hold a list, a display name or a comment (RFC 5322).
_HEADER_SPECIALS = frozenset(',;:<>()[]"\\')


@dataclass(frozen=True, slots=True)
class EmailAddress:
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        # Not full RFC 5322: enough to refuse what could break a header or isn't an address.
        # The message never names the value.
        local, at, domain = self.value.partition("@")
        if (
            not at
            or not local
            or not domain
            or "@" in domain
            or any(char.isspace() or ord(char) < 32 for char in self.value)
            or any(char in _HEADER_SPECIALS for char in self.value)
        ):
            raise ValueError("not a usable email address")

    def __repr__(self) -> str:
        return _REDACTED

    def __str__(self) -> str:
        return _REDACTED
