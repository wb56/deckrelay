"""Playlist-only persistence and independent audition with simulated audio."""

from dataclasses import replace
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from party_player.audio.cue_preview import CuePreviewPlayer, CuePreviewWorker, PreviewBounds
from party_player.audio.fake_backend import FakeAudioBackend
from party_player.controllers.playlist_cue_controller import PlaylistCueController, PlaylistCueDraft
from party_player.cue_points import CuePointRepository, CuePointService
from party_player.database.connection import Database
from party_player.models import SavedQueue, SavedQueueEntry
from party_player.queue_service import QueueService
from party_player.repositories.saved_queue_repository import SavedQueueRepository
from party_player.repositories.track_repository import TrackRepository
from party_player.repository import PartyPlayerRepository
from party_player.saved_queue_service import SavedQueueService
from tests.main_controller_test_support import build_controller
from party_player.enums import PlayerMode, DeckState


Editor = tuple[
    PlaylistCueController,
    PlaylistCueDraft,
    SavedQueueService,
    SavedQueueRepository,
    QueueService,
    CuePointService,
    SavedQueue,
]


@pytest.mark.parametrize("mode", [PlayerMode.SEMI_AUTOMATIC, PlayerMode.AUTOMATIC])
def test_add_playlist_occurrence_copies_latest_cues_and_plays_without_rewriting_queue(
    tmp_path: Path,
    mode: PlayerMode,
) -> None:
    controller, view = build_controller(tmp_path)
    try:
        controller.automatic_deck_loading = False
        service = controller._saved_queues
        assert service is not None
        saved = service._repository.save("Cues", [SavedQueueEntry(1, 1, 10, 90, 4, "snapshot")])
        entry = saved.entries[0]
        assert entry.saved_queue_entry_id is not None
        controller._queue_service.allow_duplicates = True
        old = controller._queue_service.add(1, cue_in_override=2, cue_out_override=100)
        service.save_entry_cues(saved.saved_queue_id, entry, 15, 85, 3)
        controller.add_playlist_track_to_queue(1, saved.saved_queue_id, entry.saved_queue_entry_id)
        added = controller._queue_service.entries()[-1]
        assert (added.cue_in_override, added.cue_out_override, added.fade_duration_override) == (
            15,
            85,
            3,
        )
        assert controller._queue_service.entry(old.queue_id) == old
        controller._queue_service.remove(old.queue_id)
        controller._refresh_queue()
        controller.set_player_mode(mode)
        assert controller.deck_a.model.cue_in == 15
        assert controller.deck_a.model.cue_out == 85
        expected = DeckState.PLAYING if mode is PlayerMode.AUTOMATIC else DeckState.LOADED
        assert controller.deck_a.model.state is expected
        assert not view.errors
    finally:
        controller.close()


@pytest.fixture
def editor(temporary_database: Database) -> Iterator[Editor]:
    database = temporary_database
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO tracks(file_path,title,duration_seconds) VALUES (?,?,?)",
            ("simulated.mp3", "Test", 180.0),
        )
    repository = PartyPlayerRepository(database)
    session = repository.create_session("Isolated")
    tracks = TrackRepository(database)
    queue = QueueService(repository, tracks, session.session_id)
    queue.add(1)
    saved = SavedQueueRepository(database)
    playlist = saved.save("One", [SavedQueueEntry(1, 1), SavedQueueEntry(1, 2)])
    other = saved.save("Other", [SavedQueueEntry(1, 1, 5.0, 170.0, 4.0, "snapshot")])
    cues = CuePointService(CuePointRepository(database), 7.0)
    track = tracks.get(1)
    assert track is not None
    cues.save_manual(track, 2.0, 175.0, 6.0)
    service = SavedQueueService(saved, queue, cues)
    controller = PlaylistCueController(service, cues, FakeAudioBackend, lambda: False)
    draft = controller.open(playlist.saved_queue_id, playlist.entries[0].saved_queue_entry_id or -1)
    try:
        yield controller, draft, service, saved, queue, cues, other
    finally:
        controller.close()


def test_save_changes_only_exact_occurrence_and_survives_reopen(editor: Editor) -> None:
    controller, draft, _service, saved, queue, cues, other = editor
    original_queue = queue.entries()
    original_cues = cues.get(1)
    original_other = saved.get(other.saved_queue_id)
    controller.save(draft, 12.345, 160.125, 8.5)
    reopened = controller.open(draft.playlist_id, draft.original.saved_queue_entry_id)
    assert (
        reopened.original.cue_in,
        reopened.original.cue_out,
        reopened.original.fade_duration,
    ) == (12.345, 160.125, 8.5)
    assert reopened.original.saved_queue_entry_id == draft.original.saved_queue_entry_id
    assert reopened.original.cue_source == "snapshot"
    assert saved.get(draft.playlist_id).entries[1] == SavedQueueEntry(
        1, 2, saved_queue_entry_id=saved.get(draft.playlist_id).entries[1].saved_queue_entry_id
    )
    assert saved.get(other.saved_queue_id) == original_other
    assert queue.entries() == original_queue
    assert cues.get(1) == original_cues


def test_draft_and_cancel_do_not_persist(editor: Editor) -> None:
    controller, draft, _service, saved, *_ = editor
    before = saved.get(draft.playlist_id)
    assert controller.bounds(draft, 10.0, 150.0, 3.0) == PreviewBounds(10.0, 150.0, 3.0)
    controller.preview.stop()
    assert saved.get(draft.playlist_id) == before


@pytest.mark.parametrize(
    "values", [(float("nan"), 170, 5), (10, 5, 2), (-1, 100, 4), (0, 190, 5), (0, 100, 100)]
)
def test_invalid_draft_is_rejected_without_writing(
    editor: Editor, values: tuple[float, float, float]
) -> None:
    controller, draft, _service, saved, *_ = editor
    before = saved.get(draft.playlist_id)
    with pytest.raises(ValueError):
        controller.save(draft, *values)
    assert saved.get(draft.playlist_id) == before


def test_blank_fields_inherit_and_conflicting_save_is_rejected(editor: Editor) -> None:
    controller, draft, service, _saved, *_ = editor
    assert controller.bounds(draft, None, None, None) == draft.defaults
    controller.save(draft, 10, 150, 3)
    with pytest.raises(ValueError, match="erneut öffnen"):
        controller.save(draft, 12, 155, 4)
    latest = controller.open(draft.playlist_id, draft.original.saved_queue_entry_id)
    controller.save(latest, None, None, None)
    inherited, _ = service.cue_entry(draft.playlist_id, draft.original.saved_queue_entry_id)
    assert inherited.cue_in is None and inherited.cue_source == "inherited"


def test_deleted_or_wrong_playlist_entry_cannot_be_saved(editor: Editor) -> None:
    controller, draft, _service, saved, _queue, _cues, other = editor
    with pytest.raises(ValueError, match="nicht gefunden"):
        controller.save(replace(draft, playlist_id=other.saved_queue_id), 1, 150, 5)
    saved.save("One", [SavedQueueEntry(1, 1, 20, 140, 3, "snapshot")])
    with pytest.raises(ValueError):
        controller.save(draft, 1, 150, 5)


def test_playlist_save_preserves_playing_queue_snapshot(editor: Editor) -> None:
    controller, draft, _service, _saved, queue, *_ = editor
    entry = queue.entries()[0]
    queue.set_cue_overrides(entry.queue_id, 4, 140, 5)
    queue.mark_loaded(entry.queue_id, "A")
    queue.mark_playing(entry.queue_id)
    before = queue.entries()
    controller.save(draft, 20, 150, 8)
    assert queue.entries() == before


@pytest.mark.parametrize("fail", [False, True])
def test_playlist_save_dispatches_completion_on_gui_thread(tmp_path: Path, fail: bool) -> None:
    controller, _view = build_controller(tmp_path)
    completed: list[object] = []
    failed: list[Exception] = []

    def save() -> object:
        if fail:
            raise ValueError("Eintrag geändert")
        return "saved"

    try:
        assert controller.submit_playlist_cue_save(save, completed.append, failed.append)
        assert controller._persistence_executor.drain(2.0)
        assert not completed and not failed
        controller._gui_dispatcher.process_pending_events(
            lambda event: event.payload() if callable(event.payload) else None
        )
        assert bool(failed) == fail
        assert completed == ([] if fail else ["saved"])
    finally:
        controller.close()


def test_restore_quiesce_rejects_playlist_save_without_writing(tmp_path: Path) -> None:
    controller, _view = build_controller(tmp_path)
    save = Mock()
    try:
        assert controller._persistence_executor.block_new_work()
        assert not controller.submit_playlist_cue_save(save, Mock(), Mock())
        save.assert_not_called()
    finally:
        controller._persistence_executor.resume_new_work()
        controller.close()


def test_preview_unsaved_values_pause_resume_seek_and_fade() -> None:
    backend = FakeAudioBackend()
    player = CuePreviewPlayer(lambda: backend, lambda: False)
    player.toggle(Path("simulated.mp3"), PreviewBounds(12.345, 100, 8))
    assert backend.position == 12.345 and backend.playing
    player.toggle(Path("simulated.mp3"), PreviewBounds(12.345, 100, 8))
    assert backend.paused and player.state.paused
    player.seek(34.567)
    assert player.state.position == 34.567
    player.toggle(Path("simulated.mp3"), PreviewBounds(12.345, 100, 8))
    assert backend.playing and backend.position == 34.567
    player.configure(PreviewBounds(10, 95, 10))
    backend.position = 90
    player.tick()
    assert backend.volume == 0.25
    backend.position = 95
    player.tick()
    assert not backend.playing and "Cue Out" in player.state.message


def test_preview_guard_before_start_and_after_load() -> None:
    active = False
    factory = Mock(return_value=FakeAudioBackend())
    player = CuePreviewPlayer(factory, lambda: active)
    active = True
    player.toggle(Path("simulated.mp3"), PreviewBounds(1, 100, 5))
    factory.assert_not_called()
    assert "gesperrt" in player.state.message

    class StartPlaybackOnLoad(FakeAudioBackend):
        def load(self, path: Path) -> None:
            nonlocal active
            super().load(path)
            active = True

    active = False
    backend = StartPlaybackOnLoad()
    player = CuePreviewPlayer(lambda: backend, lambda: active)
    player.toggle(Path("simulated.mp3"), PreviewBounds(1, 100, 5))
    assert not backend.playing and "gesperrt" in player.state.message


@pytest.mark.parametrize("paused", [False, True])
def test_playback_start_stops_preview_without_touching_deck(paused: bool) -> None:
    preview = FakeAudioBackend()
    deck = FakeAudioBackend()
    deck.load(Path("deck.mp3"))
    player = CuePreviewPlayer(lambda: preview, deck.is_playing)
    bounds = PreviewBounds(2, 100, 5)
    player.toggle(Path("preview.mp3"), bounds)
    if paused:
        player.toggle(Path("preview.mp3"), bounds)
    deck.play()
    player.tick()
    assert not preview.playing and not preview.paused
    assert deck.playing and deck.position == 0
    assert "Wiedergabe wurde gestartet" in player.state.message
    player.toggle(Path("preview.mp3"), bounds)
    assert not preview.playing and deck.playing


def test_worker_guard_runs_without_gui_poll_and_closes_own_backend() -> None:
    playing = Event()
    stopped = Event()
    started = Event()

    class ObservedBackend(FakeAudioBackend):
        def play(self) -> None:
            super().play()
            started.set()

        def close(self) -> None:
            super().close()
            stopped.set()

    backend = ObservedBackend()
    worker = CuePreviewWorker(lambda: backend, playing.is_set)
    try:
        worker.toggle(Path("preview.mp3"), PreviewBounds(2, 100, 5))
        assert started.wait(2)
        playing.set()
        assert stopped.wait(2)
        assert not backend.playing
    finally:
        worker.close()


def test_stopped_seek_position_is_used_on_first_play() -> None:
    backend = FakeAudioBackend()
    player = CuePreviewPlayer(lambda: backend, lambda: False)
    player.seek(34.567)
    player.toggle(Path("simulated.mp3"), PreviewBounds(2, 100, 5))
    assert backend.position == 34.567


def test_delayed_seek_stays_muted_until_position_is_confirmed() -> None:
    class DelayedSeek(FakeAudioBackend):
        def seek(self, _position_seconds: float) -> None:
            pass

    backend = DelayedSeek()
    player = CuePreviewPlayer(lambda: backend, lambda: False)
    player.toggle(Path("simulated.mp3"), PreviewBounds(20, 100, 5))
    assert backend.playing and backend.volume == 0
    backend.position = 20
    player.tick()
    assert backend.volume == 0.5


def test_cancel_during_blocking_load_prevents_audible_start() -> None:
    loading = Event()
    release = Event()
    closed = Event()
    played = Event()

    class DelayedLoad(FakeAudioBackend):
        def load(self, path: Path) -> None:
            loading.set()
            assert release.wait(2)
            super().load(path)

        def play(self) -> None:
            played.set()
            super().play()

        def close(self) -> None:
            super().close()
            closed.set()

    worker = CuePreviewWorker(DelayedLoad, lambda: False)
    try:
        worker.toggle(Path("simulated.mp3"), PreviewBounds(2, 100, 5))
        assert loading.wait(2)
        worker.stop()
        release.set()
        assert closed.wait(2)
        assert not played.is_set()
    finally:
        release.set()
        worker.close()
