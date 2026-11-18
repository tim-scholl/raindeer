"""GET /v1/me: the signed-in user's preferences and how far onboarding got (task 8.1).

A required question is missing while its `show_if` matches the answers so far and its key has no
confirmed fact. Proposed facts (from a document or an agent) answer nothing until confirmed.
"""

from datetime import date
from uuid import UUID

from raindeer.db.repositories import FactRepository, UserRepository
from raindeer.domain.kinds import Locale
from raindeer.domain.statuses import FactStatus, UserStatus
from raindeer.domain.values import CodeValue, FactValue
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError
from raindeer.queries.catalog import OnboardingCatalog, OnboardingQuestion, ShowIfAnswered


class OnboardingState(ViewModel):
    catalog_version: int
    # Question ids in catalog order; empty once onboarding has everything it requires.
    missing_required: list[str]


class MeView(ViewModel):
    locale: Locale
    plain_language: bool
    email_reminders: bool
    onboarding: OnboardingState
    # The Helsinki date the API reckons with (the demo clock's under ADR-0027): the What if form
    # offers its months from it, not from the browser's clock.
    today: date


def _shown(question: OnboardingQuestion, answers: dict[str, FactValue]) -> bool:
    rule = question.show_if
    if rule is None:
        return True
    answer = answers.get(rule.fact_key)
    if isinstance(rule, ShowIfAnswered):
        return answer is not None
    return isinstance(answer, CodeValue) and answer.value in rule.in_


async def load_me(ctx: ViewContext, user_id: UUID, onboarding: OnboardingCatalog) -> MeView:
    user = await UserRepository(ctx.session).get(user_id)
    if user is None or user.status is not UserStatus.ACTIVE:
        raise ViewNotFoundError(f"no user {user_id}")
    facts = await ctx.repo(FactRepository).list(status=FactStatus.CONFIRMED)
    answers = {fact.key: fact.value for fact in facts}
    missing = [
        question.id
        for section in onboarding.sections
        for question in section.questions
        if question.required and question.fact_key not in answers and _shown(question, answers)
    ]
    return MeView(
        **user.model_dump(include={"locale", "plain_language", "email_reminders"}),
        onboarding=OnboardingState(catalog_version=onboarding.version, missing_required=missing),
        today=ctx.today,
    )
