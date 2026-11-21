"""`seed_parameters` and `get_parameter` on the test database (task 6.1; ADR-0021 and its
amendment 2026-11-10): D12's rows seed from the recorded corpus fixtures and the reference
snapshots, a corpus quote is checked in the section version in force on `valid_from`, a second
run writes nothing, and only reviewed rows are served, in their period."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from test_corpus_ingest import count_rows, sync
from test_corpus_parameters import KELA_PAGE, entry, seed_of

from corpus_support import seed_section_version
from raindeer.commands._framework.context import Actor
from raindeer.commands.corpus.ingest_statute import CorpusActorError
from raindeer.commands.corpus.seed_parameters import (
    ParameterSeedError,
    SeedOutcome,
    load_seed,
    seed_parameters,
)
from raindeer.corpus import __main__ as corpus_cli
from raindeer.corpus.tools import NOT_FOUND, get_parameter
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    ServedParameter,
)
from raindeer.domain.ids import new_id

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)
ACTOR = Actor.system("parameter-seed")


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def served(
    factory: async_sessionmaker[AsyncSession], name: str, as_of: date
) -> ServedParameter | str:
    async with factory() as session:
        return await get_parameter(CorpusRepository(session), name, as_of)


async def sync_cited_acts(factory: async_sessionmaker[AsyncSession]) -> None:
    for statute_id in ("938/2014", "48/2026", "1412/1997"):
        await sync(factory, statute_id, languages=(Language.FIN,))


async def test_d12_seeds_from_the_fixtures_and_a_second_run_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await sync_cited_acts(session_factory)
    events_before = await count_rows(session_factory, "corpus_events")
    seed = load_seed()
    rows = len(seed.parameters)
    assert rows == 46

    first = await seed_parameters(session_factory, seed, actor=ACTOR, clock=FixedClock())

    assert first.counts == {"parameters_new": rows, "parameters_updated": 0, "parameters_same": 0}
    assert first.event_id is not None
    assert await count_rows(session_factory, "parameters") == rows
    assert await count_rows(session_factory, "corpus_events") == events_before + 1

    second = await seed_parameters(session_factory, seed, actor=ACTOR, clock=FixedClock(LATER))

    assert second.counts == {"parameters_new": 0, "parameters_updated": 0, "parameters_same": rows}
    assert second.event_id is None
    assert await count_rows(session_factory, "parameters") == rows
    assert await count_rows(session_factory, "corpus_events") == events_before + 1

    # Each period is served on its own days, with its source.
    single = "toimeentulotuki.basic_amount_single"
    before_march = await served(session_factory, single, date(2026, 2, 28))
    from_march = await served(session_factory, single, date(2026, 3, 1))
    assert isinstance(before_march, ServedParameter)
    assert isinstance(from_march, ServedParameter)
    assert (before_march.value, from_march.value) == (Decimal("596.32"), Decimal("578.43"))
    assert await served(session_factory, single, date(2027, 1, 1)) == NOT_FOUND

    rate = await served(session_factory, "housing_allowance.support_rate", date(2026, 11, 10))
    assert isinstance(rate, ServedParameter)
    assert isinstance(rate.source, CorpusParameterSource)
    async with session_factory() as session:
        version = await CorpusRepository(session).get_section_version(
            rate.source.section_version_id
        )
    assert version is not None
    assert version.in_force_on(date(2026, 1, 1))
    assert rate.source_quote in " ".join(" ".join(version.subsections).split())

    daily = await served(session_factory, "yleistuki.full_daily", date(2026, 11, 10))
    assert isinstance(daily, ServedParameter)
    assert isinstance(daily.source, ExternalParameterSource)
    assert (daily.value, daily.source.snapshot) == (Decimal("37.21"), "kela/yleistuki.txt")
    assert daily.source.published == date(2026, 11, 3)

    async with session_factory() as session:
        in_force = await CorpusRepository(session).reviewed_parameters(date(2026, 11, 10))
    # Every period in force then: all rows but the first period of the basic amount.
    assert len(in_force) == rows - 1
    assert [p.name for p in in_force] == sorted(p.name for p in in_force)


def corpus_entry(**changes: Any) -> dict[str, Any]:
    return (
        entry(
            name="test.support_rate",
            value=70,
            unit="percent",
            valid_to=None,
            source={"kind": "corpus", "statute": "938/2014", "section": "8"},
            quote="saada asumistukea 70 prosenttia",
        )
        | changes
    )


async def seed_section_8(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session, session.begin():
        await seed_section_version(
            session,
            key="8",
            subsections=("TEST Ruokakunnalla on oikeus saada asumistukea 70 prosenttia.",),
            valid_from=date(2015, 1, 1),
        )


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        (
            corpus_entry(quote="TEST asumistukea 80 prosenttia", value=80),
            "test.support_rate: the quote isn't in 938/2014 § 8 in force on 2026-01-01",
        ),
        (corpus_entry(value=75), "test.support_rate: the value 75 isn't in its quote"),
        (
            corpus_entry(source={"kind": "corpus", "statute": "938/2014", "section": "9"}),
            "test.support_rate: 938/2014 § 9 has no Finnish wording in force on 2026-01-01",
        ),
        (
            corpus_entry(valid_from=date(2014, 1, 1)),
            "test.support_rate: 938/2014 § 8 has no Finnish wording in force on 2014-01-01",
        ),
    ],
)
async def test_a_corpus_entry_is_refused(
    session_factory: async_sessionmaker[AsyncSession], changed: dict[str, Any], problem: str
) -> None:
    await seed_section_8(session_factory)

    with pytest.raises(ParameterSeedError) as refused:
        await seed_parameters(session_factory, seed_of(changed), actor=ACTOR, clock=FixedClock())

    assert refused.value.problems == (problem,)
    assert await count_rows(session_factory, "parameters") == 0


async def test_every_problem_is_listed_and_nothing_is_written(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed_section_8(session_factory)
    seed = seed_of(corpus_entry(), corpus_entry(name="test.other", value=75), entry(value=25))

    with pytest.raises(ParameterSeedError) as refused:
        await seed_parameters(session_factory, seed, actor=ACTOR, clock=FixedClock())

    assert refused.value.problems == (
        "test.other: the value 75 isn't in its quote",
        "test.water: the value 25 isn't in its quote",
    )
    assert await count_rows(session_factory, "parameters") == 0


async def test_unreviewed_rows_are_stored_but_not_served(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed_section_8(session_factory)
    seed = seed_of(
        corpus_entry(),
        entry(name="test.unreviewed", reviewed_by=None, reviewed_on=None),
    )

    outcome = await seed_parameters(session_factory, seed, actor=ACTOR, clock=FixedClock())

    assert outcome.counts["parameters_new"] == 2
    assert await served(session_factory, "test.unreviewed", date(2026, 6, 1)) == NOT_FOUND
    found = await served(session_factory, "test.support_rate", date(2026, 6, 1))
    assert isinstance(found, ServedParameter)
    assert found.value == Decimal(70)
    assert await served(session_factory, "test.support_rate", date(2025, 12, 31)) == NOT_FOUND
    async with session_factory() as session:
        names = [
            p.name for p in await CorpusRepository(session).reviewed_parameters(date(2026, 6, 1))
        ]
    assert names == ["test.support_rate"]


async def test_every_reviewed_period_is_read_for_the_rules_and_no_unreviewed_one(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # The rules carry the latest reviewed period forward (D15); an unreviewed later period of
    # the same parameter must not take its place (task 6.7).
    seed = seed_of(
        entry(),
        entry(valid_from=date(2027, 1, 1), valid_to=None, reviewed_by=None, reviewed_on=None),
        entry(name="test.unreviewed", reviewed_by=None, reviewed_on=None),
    )
    await seed_parameters(session_factory, seed, actor=ACTOR, clock=FixedClock())

    async with session_factory() as session:
        periods = await CorpusRepository(session).reviewed_parameter_periods()

    assert [(p.name, p.valid_from, p.valid_to) for p in periods] == [
        ("test.water", date(2026, 1, 1), date(2027, 1, 1))
    ]


async def test_a_reviewed_external_row_is_served_in_its_period_only(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed_parameters(session_factory, seed_of(entry()), actor=ACTOR, clock=FixedClock())

    assert await served(session_factory, "test.water", date(2025, 12, 31)) == NOT_FOUND
    first_day = await served(session_factory, "test.water", date(2026, 1, 1))
    last_day = await served(session_factory, "test.water", date(2026, 12, 31))
    assert isinstance(first_day, ServedParameter)
    assert first_day == last_day
    assert first_day.source == ExternalParameterSource.model_validate(KELA_PAGE)
    assert await served(session_factory, "test.water", date(2027, 1, 1)) == NOT_FOUND


async def test_a_changed_entry_updates_its_row_by_name_and_period(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed_parameters(session_factory, seed_of(entry()), actor=ACTOR, clock=FixedClock())
    events = await count_rows(session_factory, "corpus_events")

    noted = seed_of(entry(notes="TEST a note"))
    outcome = await seed_parameters(session_factory, noted, actor=ACTOR, clock=FixedClock(LATER))

    assert outcome.counts == {"parameters_new": 0, "parameters_updated": 1, "parameters_same": 0}
    assert await count_rows(session_factory, "parameters") == 1
    assert await count_rows(session_factory, "corpus_events") == events + 1
    async with session_factory() as session:
        (stored,) = await CorpusRepository(session).parameters_named(["test.water"])
    assert (stored.notes, stored.created_at, stored.updated_at) == ("TEST a note", NOW, LATER)


async def test_a_period_overlapping_a_stored_one_is_refused(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed_parameters(session_factory, seed_of(entry()), actor=ACTOR, clock=FixedClock())

    overlapping = seed_of(entry(valid_from=date(2026, 6, 1), valid_to=None))
    with pytest.raises(ParameterSeedError) as refused:
        await seed_parameters(session_factory, overlapping, actor=ACTOR, clock=FixedClock())

    assert refused.value.problems == (
        "test.water: the period from 2026-06-01 overlaps the stored period from 2026-01-01",
    )


HEATING = "Jos ruokakunnassa on 1 henkilö, lämmityskuluiksi hyväksytään 46 e/kk."


@pytest.mark.parametrize(
    ("changed", "fields"),
    [
        ({"value": 46, "quote": HEATING}, "value, source_quote"),
        ({"source": {**KELA_PAGE, "published": date(2026, 10, 1)}}, "source"),
        ({"unit": "days"}, "unit"),
    ],
)
async def test_a_reviewed_row_keeps_its_value_source_and_quote(
    session_factory: async_sessionmaker[AsyncSession], changed: dict[str, Any], fields: str
) -> None:
    await seed_parameters(session_factory, seed_of(entry()), actor=ACTOR, clock=FixedClock())

    with pytest.raises(ParameterSeedError) as refused:
        await seed_parameters(
            session_factory, seed_of(entry(**changed)), actor=ACTOR, clock=FixedClock(LATER)
        )

    assert refused.value.problems == (
        f"test.water: the reviewed period from 2026-01-01 is stored with another {fields};"
        " a newer source is a new period",
    )
    async with session_factory() as session:
        (stored,) = await CorpusRepository(session).parameters_named(["test.water"])
    assert (stored.value, stored.updated_at) == (Decimal(20), NOW)


async def test_an_unreviewed_row_may_change_its_value(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    unreviewed = {"reviewed_by": None, "reviewed_on": None}
    await seed_parameters(
        session_factory, seed_of(entry(**unreviewed)), actor=ACTOR, clock=FixedClock()
    )

    changed = seed_of(entry(value=46, quote=HEATING, **unreviewed))
    outcome = await seed_parameters(session_factory, changed, actor=ACTOR, clock=FixedClock())

    assert outcome.counts["parameters_updated"] == 1


async def test_a_shortened_period_makes_room_for_the_next(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    open_ended = seed_of(entry(valid_to=None))
    await seed_parameters(session_factory, open_ended, actor=ACTOR, clock=FixedClock())

    split = seed_of(entry(), entry(valid_from=date(2027, 1, 1), valid_to=None))
    outcome = await seed_parameters(session_factory, split, actor=ACTOR, clock=FixedClock(LATER))

    assert outcome.counts == {"parameters_new": 1, "parameters_updated": 1, "parameters_same": 0}
    assert await count_rows(session_factory, "parameters") == 2


async def test_only_a_system_job_seeds(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    with pytest.raises(CorpusActorError):
        await seed_parameters(
            session_factory, seed_of(entry()), actor=Actor.user(new_id()), clock=FixedClock()
        )


async def _outcome(clock: object) -> SeedOutcome:
    counts = {"parameters_new": 42, "parameters_updated": 0, "parameters_same": 0}
    return SeedOutcome(event_id=new_id(), counts=counts)


async def _refused(clock: object) -> SeedOutcome:
    raise ParameterSeedError(["test.water: the value 25 isn't in its quote"])


def test_corpus_sync_seeds_the_parameters(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(corpus_cli, "_seed_parameters", _outcome)

    assert corpus_cli.main(["--parameters"]) == 0
    assert "parameters: 42 new, 0 updated, 0 unchanged" in capsys.readouterr().out


def test_corpus_sync_reports_a_refused_seed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(corpus_cli, "_seed_parameters", _refused)

    assert corpus_cli.main(["--parameters"]) == 5
    assert "test.water: the value 25 isn't in its quote" in capsys.readouterr().err


@pytest.mark.parametrize("other", [["--fixtures"], ["--statute", "938/2014"], ["--reembed"]])
def test_the_parameter_seed_takes_no_sync_options(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], other: list[str]
) -> None:
    monkeypatch.setattr(corpus_cli, "_seed_parameters", _outcome)

    assert corpus_cli.main(["--parameters", *other]) == 2
    assert "--parameters takes no other option" in capsys.readouterr().err
