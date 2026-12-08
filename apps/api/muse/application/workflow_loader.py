from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from muse.domains.common import ValidationDomainError
from muse.infrastructure.db.sqlite_conn import SqliteDatabase


@dataclass(frozen=True)
class LoadedWorkflowSpec:
    workflow_id: str
    version: str
    sha256: str
    tunables: dict[str, Any]
    override_version: int | None = None
    source: str = "builtin_default"


_FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", re.DOTALL)
_PARAM_RE = re.compile(r"`([a-zA-Z0-9_]+)`:\s*`([^`]+)`")
_UNSAFE_SHELL_RE = re.compile(r"[;|`$]|\.\.")


class WorkflowPackLoader:
    """Loads declarative workflow metadata & tunable parameters from docs/plan/workflows/*.md + SQLite overrides (SPEC_08)."""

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
                "karaoke_highlight": True,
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
        "wf-09-zero-token-auto-editor": (
            "1.0.0",
            {
                "silence_noise_db": -35,
                "min_silence_duration_sec": 0.35,
                "speech_pad_ms": 80,
                "target_lufs": -14.0,
                "default_reframe_layout": "blur_canvas_16x9",
            },
        ),
        "wf-10-long-to-shorts-clipper": (
            "1.0.0",
            {
                "clip_min_seconds": 15,
                "clip_max_seconds": 55,
                "max_highlight_candidates": 5,
                "min_gap_between_clips_seconds": 12,
            },
        ),
        "wf-11-stock-broll-and-remix": (
            "1.0.0",
            {
                "preferred_orientation": "portrait",
                "max_broll_clip_seconds": 15,
                "require_transformative_audio_or_captions": True,
            },
        ),
    }

    NUMERIC_BOUNDS: dict[str, tuple[float, float]] = {
        "min_examples_for_high_confidence": (2, 50),
        "opening_hook_window_words": (5, 60),
        "max_input_chars_per_example": (500, 50000),
        "default_max_hook_seconds": (1, 10),
        "vi_speaking_rate_wpm": (90, 220),
        "hook_candidates_count": (1, 5),
        "min_rubric_pass_score": (5.0, 9.8),
        "subtitle_max_words_per_cue": (2, 12),
        "subtitle_max_chars_per_cue": (12, 60),
        "max_audio_video_drift_ms": (100, 2000),
        "min_samples_for_medium_confidence": (2, 100),
        "silence_noise_db": (-60, -15),
        "min_silence_duration_sec": (0.15, 5.0),
        "speech_pad_ms": (0, 500),
        "target_lufs": (-24.0, -9.0),
        "clip_min_seconds": (5, 45),
        "clip_max_seconds": (15, 90),
        "max_highlight_candidates": (1, 10),
        "min_gap_between_clips_seconds": (3, 60),
        "max_broll_clip_seconds": (3, 60),
    }

    def __init__(self, workflows_dir: Path, *, db: SqliteDatabase | None = None) -> None:
        self.workflows_dir = workflows_dir
        self.db = db

    @classmethod
    def validate_tunables(cls, workflow_id: str, candidate: dict[str, Any]) -> dict[str, Any]:
        if workflow_id not in cls.DEFAULTS:
            raise ValidationDomainError("unknown_workflow_id", f"Workflow '{workflow_id}' does not exist.")
        allowed = cls.DEFAULTS[workflow_id][1]
        cleaned: dict[str, Any] = {}
        for k, val in candidate.items():
            if k not in allowed:
                raise ValidationDomainError(
                    "disallowed_tunable_key",
                    f"Key '{k}' is not an allowed tunable for workflow '{workflow_id}'.",
                )
            default_val = allowed[k]
            if isinstance(default_val, bool):
                if not isinstance(val, bool):
                    raise ValidationDomainError("invalid_tunable_type", f"Key '{k}' must be a boolean.")
                cleaned[k] = val
            elif isinstance(default_val, (int, float)):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise ValidationDomainError("invalid_tunable_type", f"Key '{k}' must be numeric.")
                lo, hi = cls.NUMERIC_BOUNDS.get(k, (0.0, 100_000.0))
                if float(val) < lo or float(val) > hi:
                    raise ValidationDomainError(
                        "tunable_out_of_range",
                        f"Key '{k}'={val} is outside safe range [{lo}, {hi}].",
                    )
                cleaned[k] = int(val) if isinstance(default_val, int) else round(float(val), 2)
            elif isinstance(default_val, str):
                if not isinstance(val, str) or not val.strip() or len(val) > 300:
                    raise ValidationDomainError("invalid_tunable_string", f"Key '{k}' must be a non-empty string <= 300 chars.")
                if _UNSAFE_SHELL_RE.search(val):
                    raise ValidationDomainError(
                        "unsafe_tunable_characters",
                        f"Key '{k}' contains forbidden shell or path traversal characters.",
                    )
                cleaned[k] = val.strip()
            elif isinstance(default_val, list):
                if not isinstance(val, list) or len(val) != len(default_val):
                    raise ValidationDomainError("invalid_tunable_list", f"Key '{k}' must be a list of length {len(default_val)}.")
                cleaned[k] = val
            else:
                cleaned[k] = val
        return cleaned

    def load_base_without_db(self, workflow_id: str) -> LoadedWorkflowSpec:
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
                source="builtin_default",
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
            source="disk_pack",
        )

    def load(self, workflow_id: str) -> LoadedWorkflowSpec:
        base = self.load_base_without_db(workflow_id)
        if self.db is None:
            return base

        try:
            with self.db.read_conn() as conn:
                row = conn.execute(
                    """
                    SELECT version, tunables_json
                    FROM workflow_tunable_versions
                    WHERE workflow_id = ? AND status = 'active'
                    ORDER BY version DESC LIMIT 1
                    """,
                    (workflow_id,),
                ).fetchone()
        except Exception:
            row = None

        if not row:
            return base

        overrides = json.loads(row["tunables_json"])
        merged = {**base.tunables, **overrides}
        eff_sha = hashlib.sha256(
            f"{base.sha256}:override_v{row['version']}:{json.dumps(overrides, sort_keys=True)}".encode("utf-8")
        ).hexdigest()
        return LoadedWorkflowSpec(
            workflow_id=base.workflow_id,
            version=base.version,
            sha256=eff_sha,
            tunables=merged,
            override_version=int(row["version"]),
            source=f"{base.source}+override_v{row['version']}",
        )
