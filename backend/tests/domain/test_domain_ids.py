"""UUIDv7 ids follow RFC 9562 and sort by creation time."""

import random
from collections.abc import Callable

import pytest

from raindeer.domain.ids import UUIDv7Generator, id_timestamp_ms, new_id

MS_2026 = 1_790_000_000_000


def fixed_clock(ms: int) -> Callable[[], int]:
    return lambda: ms


def seeded_randbits(seed: int = 7) -> Callable[[int], int]:
    return random.Random(seed).getrandbits


def test_version_and_variant_bits() -> None:
    for _ in range(1000):
        value = new_id()
        assert value.version == 7
        # RFC 9562 variant: the two most significant bits of octet 8 are 0b10.
        assert (value.int >> 62) & 0b11 == 0b10


def test_timestamp_field_holds_unix_milliseconds() -> None:
    generate = UUIDv7Generator(clock_ms=fixed_clock(MS_2026))
    value = generate()
    assert value.int >> 80 == MS_2026
    assert id_timestamp_ms(value) == MS_2026


def test_ids_within_one_millisecond_sort_in_creation_order() -> None:
    generate = UUIDv7Generator(clock_ms=fixed_clock(MS_2026))
    ids = [generate() for _ in range(10_000)]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)
    assert all(v.version == 7 for v in ids)


def test_ids_across_milliseconds_sort_by_time() -> None:
    ticks = iter(range(MS_2026, MS_2026 + 500))
    generate = UUIDv7Generator(clock_ms=lambda: next(ticks), randbits=seeded_randbits())
    ids = [generate() for _ in range(500)]
    assert ids == sorted(ids)
    assert [id_timestamp_ms(v) for v in ids] == list(range(MS_2026, MS_2026 + 500))


def test_clock_going_backwards_keeps_order() -> None:
    times = iter([MS_2026, MS_2026 - 5, MS_2026 - 1, MS_2026 + 1])
    generate = UUIDv7Generator(clock_ms=lambda: next(times))
    ids = [generate() for _ in range(4)]
    assert ids == sorted(ids)
    assert len(set(ids)) == 4


def test_counter_overflow_moves_to_next_millisecond() -> None:
    # Random bits all ones: the first increment overflows the 74-bit random field.
    generate = UUIDv7Generator(clock_ms=fixed_clock(MS_2026), randbits=lambda n: (1 << n) - 1)
    first = generate()
    second = generate()
    assert second > first
    assert id_timestamp_ms(second) == MS_2026 + 1
    assert second.version == 7
    assert (second.int >> 62) & 0b11 == 0b10


@pytest.mark.parametrize("ms", [-1, 1 << 48])
def test_timestamp_out_of_range_raises(ms: int) -> None:
    with pytest.raises(ValueError, match="out of range"):
        UUIDv7Generator(clock_ms=fixed_clock(ms))()


def test_default_generator_is_monotonic() -> None:
    ids = [new_id() for _ in range(5000)]
    assert ids == sorted(ids)
