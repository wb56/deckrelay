"""Unsaved queue cue audition using the existing independent preview worker."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from party_player.audio.cue_preview import CuePreviewWorker, PreviewBounds
from party_player.cue_points import CuePointService
from party_player.models import Track
from party_player.queue_service import QueueService


@dataclass(frozen=True, slots=True)
class QueueCueDraft:
    queue_id: int
    track: Track
    defaults: PreviewBounds


class QueueCueController:
    """Resolve drafts on the persistence worker; never save or command a deck."""

    def __init__(
        self, queue: QueueService, cues: CuePointService, preview: CuePreviewWorker
    ) -> None:
        self._queue = queue
        self._cues = cues
        self.preview = preview

    def open(self, queue_id: int) -> QueueCueDraft:
        """Read the selected occurrence and catalog defaults without changing either."""
        entry = self._queue.entry(queue_id)
        if entry is None:
            raise ValueError("Queue-Eintrag nicht gefunden")
        track = self._queue.track(entry.track_id)
        if track is None:
            raise ValueError("Titel nicht gefunden")
        resolved = self._cues.resolve(track)
        return QueueCueDraft(
            queue_id,
            track,
            PreviewBounds(resolved.cue_in, resolved.cue_out, resolved.fade_duration),
        )

    def bounds(
        self,
        draft: QueueCueDraft,
        cue_in: float | None,
        cue_out: float | None,
        fade: float | None,
    ) -> PreviewBounds:
        """Validate unsaved queue input against the same catalog inheritance as Save."""
        values = PreviewBounds(
            draft.defaults.cue_in if cue_in is None else cue_in,
            draft.defaults.cue_out if cue_out is None else cue_out,
            draft.defaults.fade_duration if fade is None else fade,
        )
        if not all(
            isfinite(value) for value in (values.cue_in, values.cue_out, values.fade_duration)
        ):
            raise ValueError("Cue-Werte müssen endliche Zahlen sein.")
        if values.cue_out <= 0:
            raise ValueError("Für das Vorhören wird eine bekannte Titeldauer benötigt.")
        self._cues.validate_values(draft.track, values.cue_in, values.cue_out, values.fade_duration)
        return values

    def play_pause(
        self,
        draft: QueueCueDraft,
        cue_in: float | None,
        cue_out: float | None,
        fade: float | None,
    ) -> None:
        bounds = self.bounds(draft, cue_in, cue_out, fade)
        self.preview.toggle(Path(draft.track.file_path), bounds)
