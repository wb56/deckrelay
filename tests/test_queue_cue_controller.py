"""Queue-only draft persistence and independent audition with simulated audio."""

from collections.abc import Callable, Iterator
from pathlib import Path
from time import monotonic, sleep

import pytest

from party_player.audio.cue_preview import CuePreviewWorker, PreviewBounds
from party_player.audio.fake_backend import FakeAudioBackend
from party_player.controllers.main_controller import MainController
from party_player.controllers.queue_cue_controller import QueueCueController
from party_player.database.connection import Database
from party_player.models import SavedQueueEntry
from party_player.repositories.saved_queue_repository import SavedQueueRepository
from tests.main_controller_test_support import build_controller


Editor = tuple[MainController, QueueCueController, FakeAudioBackend, SavedQueueRepository]


def wait_for(predicate: Callable[[], bool]) -> None:
    deadline = monotonic() + 2.0
    while not predicate() and monotonic() < deadline:
        sleep(0.01)
    assert predicate(), "Preview worker did not reach the expected state"


@pytest.fixture
def editor(
    tmp_path: Path,
) -> Iterator[Editor]:
    main, _view = build_controller(tmp_path, diagnostics_directory=tmp_path / "diagnostics")
    main.initialize()
    main.set_automatic_deck_loading(False)
    main._queue_service.add(1)
    main._queue_service.add(1)
    track = main._library_service.get_track(1)
    assert track is not None and main._cue_points is not None
    main._cue_points.save_manual(track, 2.0, 110.0, 6.0)
    saved = SavedQueueRepository(Database(tmp_path / "test.db"))
    saved.save("Unchanged playlist", [SavedQueueEntry(1, 1, 7.0, 105.0, 4.0, "snapshot")])
    backend = FakeAudioBackend()
    worker = CuePreviewWorker(lambda: backend, main.is_audio_active)
    controller = QueueCueController(main._queue_service, main._cue_points, worker)
    try:
        yield main, controller, backend, saved
    finally:
        worker.close()
        worker._executor.drain(2.0)
        main.close()


def test_unsaved_queue_preview_transport_leaves_all_persistence_and_decks_unchanged(
    editor: Editor,
) -> None:
    main, controller, backend, saved = editor
    entries = main._queue_service.entries()
    catalog = main._cue_points.get(1)
    playlists = saved.get(saved.list_all()[0].saved_queue_id)
    decks = [
        (d.backend.file_path, d.backend.position, d.backend.playing)
        for d in (main.deck_a, main.deck_b)
    ]
    draft = controller.open(entries[0].queue_id)
    assert controller.bounds(draft, None, None, None) == PreviewBounds(2.0, 110.0, 6.0)

    controller.play_pause(draft, 12.345, 100.0, 5.0)
    wait_for(lambda: controller.preview.state.playing)
    assert backend.position == 12.345
    controller.play_pause(draft, 12.345, 100.0, 5.0)
    wait_for(lambda: controller.preview.state.paused)
    controller.preview.seek(34.567)
    wait_for(lambda: controller.preview.state.position == 34.567)
    controller.play_pause(draft, 12.345, 100.0, 5.0)
    wait_for(lambda: controller.preview.state.playing)
    assert backend.position == 34.567
    controller.preview.stop()
    wait_for(lambda: not controller.preview.state.playing and not controller.preview.state.paused)

    assert main._queue_service.entries() == entries
    assert main._cue_points.get(1) == catalog
    assert saved.get(saved.list_all()[0].saved_queue_id) == playlists
    assert [
        (d.backend.file_path, d.backend.position, d.backend.playing)
        for d in (main.deck_a, main.deck_b)
    ] == decks


def test_preview_positions_save_only_selected_queue_occurrence(editor: Editor) -> None:
    main, controller, _backend, saved = editor
    selected, other = main._queue_service.entries()
    catalog = main._cue_points.get(1)
    playlists = saved.get(saved.list_all()[0].saved_queue_id)
    draft = controller.open(selected.queue_id)
    controller.preview.seek(12.345)
    wait_for(lambda: controller.preview.state.position == 12.345)
    cue_in = controller.preview.state.position
    controller.preview.seek(98.765)
    wait_for(lambda: controller.preview.state.position == 98.765)
    cue_out = controller.preview.state.position
    controller.bounds(draft, cue_in, cue_out, 5.0)

    main.save_queue_cues(selected.queue_id, cue_in, cue_out, 5.0)

    state = main.queue_cue_state(selected.queue_id)
    assert (state.cue_in_override, state.cue_out_override) == (12.345, 98.765)
    assert main._queue_service.entry(other.queue_id) == other
    assert main._cue_points.get(1) == catalog
    assert saved.get(saved.list_all()[0].saved_queue_id) == playlists


@pytest.mark.parametrize(
    "values", [(-1, 100, 5), (80, 20, 5), (2, 100, 101), (float("nan"), 100, 5)]
)
def test_invalid_unsaved_queue_cues_do_not_start_preview_or_save(
    editor: Editor, values: tuple[float, float, float]
) -> None:
    main, controller, backend, _saved = editor
    entries = main._queue_service.entries()
    draft = controller.open(entries[0].queue_id)
    with pytest.raises(ValueError):
        controller.play_pause(draft, *values)
    assert backend.file_path is None
    assert main._queue_service.entries() == entries


@pytest.mark.parametrize("deck_id", ["A", "B"])
def test_running_deck_blocks_preview_and_preserves_queue_save_confirmation(
    editor: Editor, deck_id: str
) -> None:
    main, controller, backend, _saved = editor
    selected = main._queue_service.entries()[0]
    draft = controller.open(selected.queue_id)
    main.load_queue_track(selected.queue_id, deck_id)
    main.toggle_deck_play_pause(deck_id)
    deck = main.deck_a if deck_id == "A" else main.deck_b
    position = deck.backend.position
    original = main._queue_service.entry(selected.queue_id)
    controller.play_pause(draft, 12.0, 100.0, 5.0)
    wait_for(lambda: "gesperrt" in controller.preview.state.message)
    assert backend.file_path is None
    assert deck.backend.playing and deck.backend.position == position
    main._view.confirm_queue_cues = False
    with pytest.raises(ValueError):
        main.save_queue_cues(selected.queue_id, 12.0, 100.0, 5.0)
    assert main._queue_service.entry(selected.queue_id) == original


@pytest.mark.parametrize("paused", [False, True])
def test_deck_start_stops_queue_preview_without_changing_the_deck(
    editor: Editor, paused: bool
) -> None:
    main, controller, backend, _saved = editor
    draft = controller.open(main._queue_service.entries()[0].queue_id)
    controller.play_pause(draft, 12.0, 100.0, 5.0)
    wait_for(lambda: controller.preview.state.playing)
    if paused:
        controller.play_pause(draft, 12.0, 100.0, 5.0)
        wait_for(lambda: controller.preview.state.paused)
    main.load_catalog_track(1, "A")
    main.toggle_deck_play_pause("A")
    position = main.deck_a.backend.position
    wait_for(lambda: "Wiedergabe wurde gestartet" in controller.preview.state.message)
    assert not backend.playing and not backend.paused
    assert main.deck_a.backend.playing and main.deck_a.backend.position == position


def test_cancelled_queue_audition_does_not_persist_draft(editor: Editor) -> None:
    main, controller, _backend, saved = editor
    entries = main._queue_service.entries()
    playlists = saved.get(saved.list_all()[0].saved_queue_id)
    catalog = main._cue_points.get(1)
    draft = controller.open(entries[0].queue_id)
    controller.play_pause(draft, 14.0, 90.0, 3.0)
    wait_for(lambda: controller.preview.state.playing)
    controller.preview.stop()
    wait_for(lambda: not controller.preview.state.playing)
    assert main._queue_service.entries() == entries
    assert main._cue_points.get(1) == catalog
    assert saved.get(saved.list_all()[0].saved_queue_id) == playlists
