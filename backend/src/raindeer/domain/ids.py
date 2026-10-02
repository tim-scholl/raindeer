"""UUIDv7 ids (RFC 9562), monotonic within one process. Python 3.12's stdlib has no uuid7."""

import secrets
import threading
import time
from collections.abc import Callable
from uuid import UUID

_RAND_BITS = 74  # rand_a (12) + rand_b (62)
_RAND_MASK = (1 << _RAND_BITS) - 1


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _layout(unix_ms: int, rand: int) -> UUID:
    if not 0 <= unix_ms < 1 << 48:
        raise ValueError(f"UUIDv7 timestamp out of range: {unix_ms} ms")
    rand_a = rand >> 62
    rand_b = rand & ((1 << 62) - 1)
    value = (unix_ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return UUID(int=value)


class UUIDv7Generator:
    """Generates UUIDv7 ids that sort in creation order.

    Monotonicity follows RFC 9562 section 6.2, method 2: within one millisecond (or when the
    clock goes backwards) the 74 random bits are incremented instead of redrawn.
    """

    def __init__(
        self,
        clock_ms: Callable[[], int] = _now_ms,
        randbits: Callable[[int], int] = secrets.randbits,
    ) -> None:
        self._clock_ms = clock_ms
        self._randbits = randbits
        self._lock = threading.Lock()
        self._last_ms = -1
        self._last_rand = 0

    def __call__(self) -> UUID:
        with self._lock:
            now = self._clock_ms()
            if now > self._last_ms:
                self._last_ms = now
                self._last_rand = self._randbits(_RAND_BITS)
            else:
                self._last_rand += 1
                if self._last_rand > _RAND_MASK:
                    # Random field exhausted: borrow the next millisecond.
                    self._last_ms += 1
                    self._last_rand = self._randbits(_RAND_BITS)
            return _layout(self._last_ms, self._last_rand)


# Process-wide state. A forked child inherits it; worker processes that fork after generating
# ids could repeat one within the same millisecond (not the case with the current process model).
new_id = UUIDv7Generator()


def id_timestamp_ms(value: UUID) -> int:
    """Unix milliseconds stored in a UUIDv7."""
    return value.int >> 80
