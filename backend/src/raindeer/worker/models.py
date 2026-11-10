"""The worker's model clients, built once from the settings.

One client serves intake and the agents, except when the demo records (ADR-0027, amendment
2026-11-08): then intake replays its cassettes and the agents' client records their calls (the
explanations, the drafter's texts, their verification) to `worker.json`.
"""

from dataclasses import dataclass

from raindeer.agents.explainer import ExplainerModels
from raindeer.config import Settings
from raindeer.intake.ocr import ocr_provider_from_settings
from raindeer.intake.pipeline import IntakeModels
from raindeer.llm.client import LlmClient


@dataclass(frozen=True)
class WorkerModels:
    intake: IntakeModels
    # The explain, draft and verify calls, and the search fallback's embed and rerank.
    explainer: ExplainerModels

    async def aclose(self) -> None:
        await self.intake.llm.aclose()
        if self.explainer.llm is not self.intake.llm:
            await self.explainer.llm.aclose()


def build_worker_models(settings: Settings) -> WorkerModels:
    intake_llm = LlmClient.from_settings(settings)
    records_agents = (
        settings.llm_replay_mode == "record" and settings.llm_agent_cassettes is not None
    )
    agents_llm = (
        LlmClient.from_settings(settings, tracer=intake_llm.tracer, record_as="worker")
        if records_agents
        else intake_llm
    )
    return WorkerModels(
        intake=IntakeModels(
            llm=intake_llm,
            ocr=ocr_provider_from_settings(settings, intake_llm),
            image_path=settings.intake_image_path,
        ),
        explainer=ExplainerModels(llm=agents_llm, embedder=agents_llm, reranker=agents_llm),
    )
