"""Playlist-scoped cue drafts and independent audition, without queue mutation."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from party_player.audio.base import AudioBackend
from party_player.audio.cue_preview import CuePreviewWorker, PreviewBounds
from party_player.cue_points import CuePointService
from party_player.models import SavedQueueEntry, Track
from party_player.saved_queue_service import SavedQueueService


@dataclass(frozen=True, slots=True)
class PlaylistCueDraft:
    playlist_id: int
    original: SavedQueueEntry
    track: Track
    defaults: PreviewBounds


class PlaylistCueController:
    """Load/save on the persistence worker; audition I/O stays on its own worker."""

    def __init__(
        self,
        playlists: SavedQueueService,
        cues: CuePointService,
        preview_factory: Callable[[], AudioBackend],
        playback_active: Callable[[], bool],
    ) -> None:
        self._playlists = playlists
        self._cues = cues
        self.preview = CuePreviewWorker(preview_factory, playback_active)

    def open(self, playlist_id: int, entry_id: int) -> PlaylistCueDraft:
        entry, track = self._playlists.cue_entry(playlist_id, entry_id)
        resolved = self._cues.resolve(track)
        return PlaylistCueDraft(
            playlist_id,
            entry,
            track,
            PreviewBounds(resolved.cue_in, resolved.cue_out, resolved.fade_duration),
        )

    @staticmethod
    def bounds(
        draft: PlaylistCueDraft,
        cue_in: float | None,
        cue_out: float | None,
        fade: float | None,
    ) -> PreviewBounds:
        """Resolve unsaved input against title defaults and reuse snapshot validation."""
        values = PreviewBounds(
            draft.defaults.cue_in if cue_in is None else cue_in,
            draft.defaults.cue_out if cue_out is None else cue_out,
            draft.defaults.fade_duration if fade is None else fade,
        )
        SavedQueueService.validate_snapshot(
            replace(
                draft.original,
                cue_in=values.cue_in,
                cue_out=values.cue_out,
                fade_duration=values.fade_duration,
            ),
            draft.track,
        )
        if values.cue_out <= 0:
            raise ValueError("Für das Vorhören wird eine bekannte Titeldauer benötigt.")
        return values

    def save(
        self,
        draft: PlaylistCueDraft,
        cue_in: float | None,
        cue_out: float | None,
        fade: float | None,
    ) -> None:
        self.bounds(draft, cue_in, cue_out, fade)
        self._playlists.save_entry_cues(draft.playlist_id, draft.original, cue_in, cue_out, fade)

    def play_pause(
        self,
        draft: PlaylistCueDraft,
        cue_in: float | None,
        cue_out: float | None,
        fade: float | None,
    ) -> None:
        bounds = self.bounds(draft, cue_in, cue_out, fade)
        self.preview.toggle(Path(draft.track.file_path), bounds)

    def close(self) -> None:
        self.preview.close()
