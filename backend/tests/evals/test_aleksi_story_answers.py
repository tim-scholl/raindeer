"""The Aleksi story answers onboarding with the persona's own answers (task 9.3, D12).

The Playwright story reads `frontend/e2e/aleksi-onboarding.json` (no YAML parser in the frontend);
this test holds that file equal to `evals/personas/aleksi.yaml`, so the demo's case file and the
seeded one never differ.
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_the_story_answers_are_the_persona_file_answers() -> None:
    persona = yaml.safe_load((ROOT / "evals" / "personas" / "aleksi.yaml").read_text("utf-8"))
    story = json.loads((ROOT / "frontend" / "e2e" / "aleksi-onboarding.json").read_text("utf-8"))

    assert story == json.loads(json.dumps(persona["onboarding"], default=str))
