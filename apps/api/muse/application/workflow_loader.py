from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class LoadedWorkflowSpec:
    workflow_id: str
    version: str
    sha256: str
    tunables: dict[str, Any]


_FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", re.DOTALL)
_PARAM_RE = re.compile(r"`([a-zA-Z0-9_]+)`:\s*`([^`]+)`")


class WorkflowPackLoader:
    """Loads declarative workflow metadata & tunable parameters from docs/plan/workflows/*.md.

    Per D-002 & D-003: local workflow Markdown files are the single source of truth when present,
    allowing prompt/rubric/parameter tuning without modifying Python code, while providing safe
    defaults when gitignored workflow files are absent (e.g. clean CI checkouts).
    """

    DEFAULTS: dict[str, tuple[str, dict[str, Any]]] = {
        "wf-01-channel-dna-extractor": (
            "1.0.0",
            {
                "min_examples_for_high_confidence": 5,
                "opening_hook_window_words": 20,
                "max_input_chars_per_example": 12000,
            },
        ),
        "wf-02-channel-skill-synthesizer": (
            "1.0.0",
            {
                "enable_clarity_critic": True,
                "default_max_hook_seconds": 3,
            },
        ),
        "wf-03-shorts-script-and-storyboard": (
            "1.0.0",
            {
                "vi_speaking_rate_wpm": 135,
                "scene_duration_seconds_range": [3, 6],
                "hook_candidates_count": 3,
                "min_rubric_pass_score": 8.0,
            },
        ),
        "wf-04-visual-and-voice-pack": (
            "1.0.0",
            {
                "default_visual_style_prefix": "Clean modern editorial infographic illustration, soft studio lighting, high contrast focal subject",
                "negative_visual_constraints": "no text, no watermark, no blurry hands, no copyrighted logos",
                "subtitle_max_words_per_cue": 6,
                "subtitle_max_chars_per_cue": 28,
            },
        ),
        "wf-05-render-and-qa-gate": (
            "1.0.0",
            {
                "max_audio_video_drift_ms": 600,
                "default_template_id": "shorts_kenburns_clean_v1",
            },
        ),
        "wf-06-publish-preflight-and-reconcile": (
            "1.0.0",
            {
                "default_privacy_status": "private",
            },
        ),
        "wf-07-opportunity-research-and-scoring": (
            "1.0.0",
            {
                "weights_version": "1.0.0",
            },
        ),
        "wf-08-analytics-cohort-and-learning": (
            "1.0.0",
            {
                "min_samples_for_medium_confidence": 5,
            },
        ),
    }

    def __init__(self, workflows_dir: Path) -> None:
        self.workflows_dir = workflows_dir

    def load(self, workflow_id: str) -> LoadedWorkflowSpec:
        default_version, default_tunables = self.DEFAULTS.get(workflow_id, ("1.0.0", {}))
        tunables = dict(default_tunables)
        candidate = self.workflows_dir / f"{workflow_id}.md"

        if not candidate.exists():
            digest = hashlib.sha256(f"{workflow_id}:{default_version}:builtin".encode("utf-8")).hexdigest()
            return LoadedWorkflowSpec(
                workflow_id=workflow_id,
                version=default_version,
                sha256=digest,
                tunables=tunables,
            )

        raw = candidate.read_text(encoding="utf-8")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        version = default_version

        fm_match = _FRONTMATTER_RE.match(raw)
        if fm_match:
            meta = yaml.safe_load(fm_match.group(1)) or {}
            if isinstance(meta, dict):
                version = str(meta.get("version", default_version))

        for key, raw_val in _PARAM_RE.findall(raw):
            if key in tunables:
                try:
                    parsed = yaml.safe_load(raw_val)
                    tunables[key] = parsed
                except yaml.YAMLError:
                    pass

        return LoadedWorkflowSpec(
            workflow_id=workflow_id,
            version=version,
            sha256=digest,
            tunables=tunables,
        )
