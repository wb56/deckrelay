"""Immutable result model for state-neutral automatic-selection previews."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from party_player.selection_decision import SelectionRationale
from party_player.models import SavedQueueEntry


class SelectionPreviewCompletion(StrEnum):
    REQUESTED_DEPTH_REACHED = "REQUESTED_DEPTH_REACHED"
    NO_SAFE_CANDIDATE = "NO_SAFE_CANDIDATE"


@dataclass(frozen=True, slots=True)
class SelectionPreviewStep:
    position: int
    track_id: int
    title: str
    artist: str
    relaxation_stage: str
    rationale: SelectionRationale
    cue_snapshot: SavedQueueEntry | None = None


@dataclass(frozen=True, slots=True)
class SelectionPreviewPlanningBasis:
    """Path-free facts required to adopt exactly one displayed preview."""

    session_id: int
    configuration_digest: str
    rationale_schema_version: int
    previous_track_id: int | None
    history_fingerprint: str


@dataclass(frozen=True, slots=True)
class SelectionPreview:
    preview_id: str
    created_at: datetime
    requested_depth: int
    achieved_depth: int
    steps: tuple[SelectionPreviewStep, ...]
    completion_reason: SelectionPreviewCompletion
    warning: str = (
        "Momentaufnahme: Queue-Eingriffe, Wünsche, Metadatenänderungen, Dateifehler "
        "oder zwischenzeitliche Wiedergaben können die spätere reale Folge verändern."
    )
    schema_version: int = 2
    completion_rationale: SelectionRationale | None = None
    planning_basis: SelectionPreviewPlanningBasis | None = None
    supply_playlist_id: int | None = None
    unavailable_candidate_count: int = 0
