"""Focused start-dialog staging and entry-specific repetition-release tests."""

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from party_player.enums import CompletionStatus, QueueStatus
from party_player.repetition_policy import PersistentRepetitionService, RepetitionHistoryRepository
from party_player.track_selection import SelectionDecision, TrackSelectionService
from party_player.ui.dialogs import AutomaticStartDialog
from party_player.ui.main_window import MainWindow
from tests.main_controller_test_support import build_controller


def _controller(tmp_path: Path) -> Any:
    controller, _view = build_controller(tmp_path, track_count=3)
    controller.initialize()
    controller.set_player_mode("manual")
    queue = controller._queue_service
    now = datetime.now()
    queue._repository.add_history(
        queue.session_id, 1, "A", now, CompletionStatus.COMPLETED, 120, completed_at=now
    )
    repetition = PersistentRepetitionService(
        RepetitionHistoryRepository(queue._repository._database)
    )
    controller._repetition = repetition
    queue._selection_service = TrackSelectionService((repetition,))
    for track_id in (1, 2, 1):
        queue.add(track_id)
    return controller


@pytest.mark.parametrize("index,code", [(0, "TRACK_REPETITION"), (1, "ARTIST_REPETITION")])
def test_start_release_preview_is_local_and_confirm_releases_only_one_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: int, code: str
) -> None:
    controller = _controller(tmp_path)
    queue = controller._queue_service
    entries = queue.entries()
    selected = entries[index]
    overrides = frozenset({selected.queue_id})
    assert queue.preview_candidate_decision(selected).code == code

    original = controller.automatic_start_preview()
    summary, choices = controller.automatic_start_preview(repetition_overrides=overrides)
    assert "Voraussichtlich spielbar: 1" in summary
    assert "Durch Regeln blockiert: 2" in summary
    assert selected.queue_id not in dict(choices)
    assert queue.entries() == entries
    assert controller.automatic_start_preview() == original
    assert not controller._repetition.operator_override_applies(selected)
    assert queue._repository.repetition_override_queue_ids(queue.session_id) == set()

    # Keep playback preparation separate: this test checks the release/start boundary.
    monkeypatch.setattr(controller, "_auto_load", lambda: None)
    controller.start_automatic_queue(repetition_overrides=overrides)

    assert queue._repository.repetition_override_queue_ids(queue.session_id) == overrides
    assert queue.preview_candidate_decision(selected).accepted
    for entry in entries:
        assert controller._repetition.operator_override_applies(entry) == (entry == selected)
        if entry != selected:
            assert not queue.preview_candidate_decision(entry).accepted


@pytest.mark.parametrize("code", ["TRACK_BLOCKED", "ARTIST_BLOCKED", "TRACK_MISSING"])
def test_start_release_cannot_bypass_other_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    controller = _controller(tmp_path)
    queue = controller._queue_service
    entry = queue.entries()[0]

    class OtherBlock:
        def evaluate(self, _entry: Any, _track: Any) -> SelectionDecision:
            return SelectionDecision.reject(code, reason="Andere Sperre")

    # The repetition rejection can conceal a later hard exclusion.
    queue._selection_service = TrackSelectionService((controller._repetition, OtherBlock()))
    overrides = frozenset({entry.queue_id})
    summary, choices = controller.automatic_start_preview(repetition_overrides=overrides)
    assert "Voraussichtlich spielbar: 0" in summary
    assert "Andere Sperre" in summary
    assert entry.queue_id not in dict(choices)
    monkeypatch.setattr(controller, "_auto_load", lambda: pytest.fail("must not start"))
    controller.start_automatic_queue(repetition_overrides=overrides)
    assert controller._view.queue_warnings
    assert not controller._repetition.operator_override_applies(entry)
    assert queue._repository.repetition_override_queue_ids(queue.session_id) == set()

    queue._selection_service = TrackSelectionService((OtherBlock(), controller._repetition))
    assert controller.automatic_start_preview()[1] == []


def test_start_release_ignores_entries_before_selected_start(tmp_path: Path) -> None:
    controller = _controller(tmp_path)
    entries = controller._queue_service.entries()
    controller._selected_queue_entry_id = entries[1].queue_id
    _, choices = controller.automatic_start_preview(from_selected=True)
    assert entries[0].queue_id not in dict(choices)


@pytest.mark.parametrize("status", [QueueStatus.SKIPPED, QueueStatus.PLAYED])
def test_start_release_revalidates_queue_status(tmp_path: Path, status: QueueStatus) -> None:
    controller = _controller(tmp_path)
    queue = controller._queue_service
    entry = queue.entries()[0]
    queue._repository._update_queue_status(
        entry.queue_id, status, expected_status=QueueStatus.WAITING
    )
    controller.start_automatic_queue(repetition_overrides=frozenset({entry.queue_id}))
    assert controller._view.queue_warnings
    assert not controller._repetition.operator_override_applies(entry)


@pytest.mark.parametrize("confirm", [False, True])
def test_dialog_stages_selection_refreshes_preview_and_discards_on_cancel(confirm: bool) -> None:
    dialog = cast(Any, object.__new__(AutomaticStartDialog))
    dialog.result = None
    dialog._overrides = frozenset()
    calls: list[frozenset[int]] = []

    def preview(overrides: frozenset[int]) -> tuple[str, list[tuple[int, str]]]:
        calls.append(overrides)
        return ("updated" if overrides else "original", [] if overrides else [(7, "1. Song")])

    rendered: list[str] = []
    dialog._preview = preview
    dialog._summary = SimpleNamespace(configure=lambda **kw: rendered.append(kw["text"]))
    dialog._selection = SimpleNamespace(
        configure=lambda **_kw: None, set=lambda _value: None, get=lambda: "1. Song"
    )
    dialog._release_frame = SimpleNamespace(grid=lambda: None, grid_remove=lambda: None)
    closed: list[bool] = []
    dialog.grab_current = lambda: None
    dialog.destroy = lambda: closed.append(True)
    dialog._refresh()
    dialog._release_selected()
    assert calls == [frozenset(), frozenset({7})]
    assert rendered == ["original", "updated"]
    assert dialog.result is None
    (dialog._confirm if confirm else dialog._cancel)()
    assert dialog.result == (frozenset({7}) if confirm else None)
    assert closed == [True]


@pytest.mark.parametrize("result", [None, frozenset(), frozenset({7})])
def test_main_window_starts_only_after_dialog_confirmation(
    monkeypatch: pytest.MonkeyPatch, result: frozenset[int] | None
) -> None:
    calls: list[dict[str, Any]] = []
    controller = SimpleNamespace(
        is_automatic_queue_paused=lambda: False,
        automatic_start_has_earlier_waiting_entries=lambda: False,
        automatic_start_preview=lambda **_kw: ("preview", []),
        start_automatic_queue=lambda **kw: calls.append(kw),
    )
    window = SimpleNamespace(
        _controller=controller, _automatic_queue_active=False, wait_window=lambda _dialog: None
    )
    monkeypatch.setattr(
        "party_player.ui.main_window.AutomaticStartDialog",
        lambda _parent, _preview: SimpleNamespace(result=result),
    )
    MainWindow._toggle_automatic_queue(cast(Any, window))
    assert calls == (
        []
        if result is None
        else [dict(from_selected=False, skip_earlier=True, repetition_overrides=result)]
    )
