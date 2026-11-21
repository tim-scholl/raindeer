"""The registry refuses inconsistent commands, and every real command's policy is pinned here."""

from collections.abc import Sequence

import pytest
from pydantic import ConfigDict

from raindeer.commands import registry
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    Registry,
    UnknownCommandError,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef

USER, AGENT, SYSTEM = ActorKind.USER, ActorKind.AGENT, ActorKind.SYSTEM

# Every registered command with the actor kinds it accepts and its agent mode. A new command
# adds its line here, so a policy change is always a visible diff.
EXPECTED_POLICIES: dict[str, tuple[frozenset[ActorKind], AgentMode]] = {
    "accept_finding": (frozenset({USER}), AgentMode.FORBIDDEN),
    "add_obligation": (frozenset({USER, AGENT}), AgentMode.PROPOSE),
    "advance_obligations": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "advance_draft_status": (frozenset({USER}), AgentMode.FORBIDDEN),
    # The reminder job only (ADR-0019).
    "cancel_notification": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "answer_onboarding": (frozenset({USER, AGENT}), AgentMode.PROPOSE),
    "complete_deadline": (frozenset({USER}), AgentMode.FORBIDDEN),
    "confirm_fact": (frozenset({USER}), AgentMode.FORBIDDEN),
    # Users only until agents get scenarios (D18, ADR-0029).
    "confirm_life_event": (frozenset({USER}), AgentMode.FORBIDDEN),
    "correct_fact": (frozenset({USER}), AgentMode.FORBIDDEN),
    "create_draft": (frozenset({USER, AGENT}), AgentMode.DIRECT),
    "delete_account": (frozenset({USER}), AgentMode.FORBIDDEN),
    # Runs directly only for a draft an agent created in the same thread (ADR-0025).
    "discard_draft": (frozenset({USER, AGENT}), AgentMode.PROPOSE),
    "dismiss_deadline": (frozenset({USER, AGENT}), AgentMode.PROPOSE),
    # Takes a failed document off Now only; agents don't (task 13.1).
    "dismiss_document": (frozenset({USER}), AgentMode.FORBIDDEN),
    "dismiss_fact": (frozenset({USER}), AgentMode.FORBIDDEN),
    "dismiss_finding": (frozenset({USER}), AgentMode.FORBIDDEN),
    "end_obligation": (frozenset({USER}), AgentMode.FORBIDDEN),
    "export_case_file": (frozenset({USER}), AgentMode.FORBIDDEN),
    # The intake job only (ADR-0015, ADR-0016).
    "fail_document": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "generate_draft_text": (frozenset({USER, AGENT}), AgentMode.DIRECT),
    # The daily job only (ADR-0018).
    "mark_deadlines_missed": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "mark_notification_sent": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    # Only from POST /v1/chat (ADR-0023).
    "post_chat_message": (frozenset({USER}), AgentMode.FORBIDDEN),
    # The benefits job and the seed only (ADR-0028, task 6.7).
    "recompute_benefits": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    # The chat turn's code only, never a tool (task 7.13).
    "record_chat_answer": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    # The cross-check job only (ADR-0016).
    "record_crosscheck": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "record_extraction": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    # The student's own entry of their study aid (ADR-0034, 2).
    "record_study_aid": (frozenset({USER}), AgentMode.FORBIDDEN),
    # The drafter job only (task 7.14).
    "record_draft_text": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    # The explainer job only (ADR-0024).
    "record_explanation": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "register_document": (frozenset({USER, SYSTEM}), AgentMode.FORBIDDEN),
    "register_user": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "request_explanation": (frozenset({USER}), AgentMode.FORBIDDEN),
    "retry_document": (frozenset({USER}), AgentMode.FORBIDDEN),
    # Agents can't review documents until an ADR gives them a propose mode (ADR-0016).
    "review_document": (frozenset({USER}), AgentMode.FORBIDDEN),
    "save_scenario": (frozenset({USER}), AgentMode.FORBIDDEN),
    "start_document_intake": (frozenset({SYSTEM}), AgentMode.FORBIDDEN),
    "track_deadline": (frozenset({USER, AGENT}), AgentMode.PROPOSE),
    "update_draft_fields": (frozenset({USER, AGENT}), AgentMode.DIRECT),
    "update_preferences": (frozenset({USER}), AgentMode.FORBIDDEN),
}


class Empty(CommandInput):
    pass


async def _handler(ctx: CommandContext, input: Empty) -> Sequence[ResultRef]:
    return []


async def _no_user(session: object, input: Empty) -> None:
    return None


def test_every_command_has_an_expected_policy() -> None:
    assert {spec.name for spec in registry} == set(EXPECTED_POLICIES)


@pytest.mark.parametrize("name", sorted(EXPECTED_POLICIES))
@pytest.mark.parametrize("kind", list(ActorKind))
def test_actor_policy(name: str, kind: ActorKind) -> None:
    actors, mode = EXPECTED_POLICIES[name]
    spec = registry.get(name)
    assert spec.agent_mode is mode
    assert spec.permits(kind) is (kind in actors)


def test_http_routable_commands_are_those_a_user_may_call() -> None:
    routable = {spec.name for spec in registry if spec.http_routable}
    assert routable == {name for name, (actors, _) in EXPECTED_POLICIES.items() if USER in actors}
    assert "register_user" not in routable


def test_unknown_command() -> None:
    with pytest.raises(UnknownCommandError):
        registry.get("no_such_command")


def test_duplicate_name_is_refused() -> None:
    fresh = Registry()
    fresh.command("thing", input=Empty, actors={USER})(_handler)
    with pytest.raises(ValueError, match="already registered"):
        fresh.command("thing", input=Empty, actors={USER})(_handler)


@pytest.mark.parametrize("name", ["Thing", "thing-x", "1thing", "", "a" * 65])
def test_name_must_be_an_identifier(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        Registry().command(name, input=Empty, actors={USER})(_handler)


def test_actors_must_not_be_empty() -> None:
    with pytest.raises(ValueError, match="actor"):
        Registry().command("thing", input=Empty, actors=set())(_handler)


def test_agent_actor_needs_a_mode_other_than_forbidden() -> None:
    with pytest.raises(ValueError, match="agent_mode"):
        Registry().command("thing", input=Empty, actors={USER, AGENT})(_handler)


@pytest.mark.parametrize("mode", [AgentMode.DIRECT, AgentMode.PROPOSE])
def test_agent_mode_without_agent_actor_is_refused(mode: AgentMode) -> None:
    with pytest.raises(ValueError, match="agent_mode"):
        Registry().command("thing", input=Empty, actors={USER}, agent_mode=mode)(_handler)


def test_handles_proposals_needs_propose_mode() -> None:
    with pytest.raises(ValueError, match="handles_proposals"):
        Registry().command(
            "thing",
            input=Empty,
            actors={USER, AGENT},
            agent_mode=AgentMode.DIRECT,
            handles_proposals=True,
        )(_handler)


def test_existing_user_only_on_system_only_commands() -> None:
    with pytest.raises(ValueError, match="existing_user"):
        Registry().command("thing", input=Empty, actors={USER, SYSTEM}, existing_user=_no_user)(
            _handler
        )


@pytest.mark.parametrize("actors", [{USER, SYSTEM}, {SYSTEM}])
def test_deletes_user_only_on_user_only_commands(actors: set[ActorKind]) -> None:
    with pytest.raises(ValueError, match="deletes_user"):
        Registry().command("thing", input=Empty, actors=actors, deletes_user=True)(_handler)


def test_only_delete_account_deletes_the_user() -> None:
    assert [spec.name for spec in registry if spec.deletes_user] == ["delete_account"]


def test_input_must_be_a_command_input() -> None:
    from pydantic import BaseModel

    class Loose(BaseModel):
        text: str

    with pytest.raises(TypeError, match="CommandInput"):
        Registry().command("thing", input=Loose, actors={USER})(_handler)  # type: ignore[type-var]


def test_input_must_stay_frozen_and_strict() -> None:
    class Relaxed(CommandInput):
        model_config = ConfigDict(extra="allow")

    with pytest.raises(TypeError, match="extra"):
        Registry().command("thing", input=Relaxed, actors={USER})(_handler)
