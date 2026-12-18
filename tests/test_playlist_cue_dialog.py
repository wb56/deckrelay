"""Display-independent dialog command, cancellation and position-transfer checks."""

from types import SimpleNamespace
from collections.abc import Callable
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, cast
from unittest.mock import Mock

import pytest

from party_player.audio.cue_preview import CuePreviewState, PreviewBounds
from party_player.controllers.playlist_cue_controller import PlaylistCueDraft
from party_player.models import SavedQueue, SavedQueueEntry, Track
from party_player.ui.playlist_cue_dialog import PlaylistCueDialog
from party_player.ui.main_window import MainWindow
from party_player.ui import main_window
from party_player.window_geometry import (
    DisplaySnapshot,
    MonitorGeometry,
    Rect,
    StoredWindowGeometry,
    WindowInsets,
    resolve_child_window_geometry,
)


class Field:
    def __init__(self, value: str = "") -> None:
        self.value = value
        self.options: dict[str, object] = {}

    def get(self) -> str:
        return self.value

    def delete(self, *_args: object) -> None:
        self.value = ""

    def insert(self, _index: object, value: str) -> None:
        self.value = value

    def configure(self, **options: object) -> None:
        self.options.update(options)


def test_playlist_cue_creation_is_reserved_before_reentrant_tk_events(monkeypatch: Any) -> None:
    view = SimpleNamespace(
        _playlist_cue_controller=Mock(),
        _controller=Mock(),
        _playlist_cue_dialog=None,
        _playlist_cue_opening=False,
    )
    created = []

    def create(*args: object) -> Mock:
        created.append(args)
        if len(created) == 1:
            MainWindow._edit_playlist_cues(view, 1, 2)
        return Mock()

    monkeypatch.setattr(main_window, "PlaylistCueDialog", create)
    MainWindow._edit_playlist_cues(view, 1, 2)
    assert len(created) == 1


def test_playlist_cue_uses_playlist_as_parent_and_reuses_open_dialog(monkeypatch: Any) -> None:
    view = SimpleNamespace(
        _playlist_cue_controller=Mock(),
        _controller=Mock(),
        _playlist_cue_dialog=None,
        _playlist_cue_opening=False,
    )
    create = Mock()
    monkeypatch.setattr(main_window, "PlaylistCueDialog", create)
    parent = Mock()
    MainWindow._edit_playlist_cues(view, 1, 2, parent=parent)
    assert create.call_args.args[0] is parent
    MainWindow._edit_playlist_cues(view, 1, 2, parent=parent)
    create.assert_called_once()


def dialog_double() -> Any:
    draft = PlaylistCueDraft(
        1,
        SavedQueueEntry(1, 1, saved_queue_entry_id=1),
        Track(1, "simulated.mp3", "Test", "", "", 180),
        PreviewBounds(0, 180, 7),
    )
    controller = Mock()
    controller.preview.state = CuePreviewState(42.125, True)
    controller.bounds.return_value = PreviewBounds(10.5, 120, 8)
    dialog = SimpleNamespace(
        _controller=controller,
        _draft=draft,
        _closed=False,
        _saving=False,
        _fields=[Field("10,5"), Field("120"), Field("8")],
        _error=Field(),
        _save_button=Field(),
        _cancel=Field(),
        _play=Field(),
        _poll_after="poll-id",
        after_cancel=Mock(),
        destroy=Mock(),
        grab_current=lambda: None,
        _submit=Mock(return_value=True),
        _save_submit=Mock(return_value=True),
    )
    for name in ("_values", "_values_changed", "_close", "_saved", "_failed"):
        setattr(dialog, name, getattr(PlaylistCueDialog, name).__get__(dialog))
    return dialog


def test_position_transfer_uses_preview_and_keeps_millisecond_precision() -> None:
    dialog = dialog_double()
    PlaylistCueDialog._adopt_position(dialog, 0)
    assert dialog._fields[0].get() == "42.125"
    assert dialog._fields[1].get() == "120"
    dialog._controller.preview.state = CuePreviewState(105.375, paused=True)
    PlaylistCueDialog._adopt_position(dialog, 1)
    assert dialog._fields[1].get() == "105.375"
    dialog._controller.preview.configure.assert_called()
    dialog._controller.save.assert_not_called()


def test_cancel_stops_preview_cancels_poll_and_does_not_save() -> None:
    dialog = dialog_double()
    PlaylistCueDialog._close(dialog)
    dialog._controller.preview.stop.assert_called_once()
    dialog._controller.save.assert_not_called()
    dialog._submit.assert_not_called()
    dialog._save_submit.assert_not_called()
    dialog.after_cancel.assert_called_once_with("poll-id")
    dialog.destroy.assert_called_once()
    assert dialog._closed


def test_play_passes_current_unsaved_fields() -> None:
    dialog = dialog_double()
    PlaylistCueDialog._play_pause(dialog)
    dialog._controller.play_pause.assert_called_once_with(dialog._draft, 10.5, 120, 8)


def test_save_submits_only_captured_draft_and_closes_after_success() -> None:
    dialog = dialog_double()
    PlaylistCueDialog._save(dialog)
    assert dialog._saving and not dialog._closed
    task, completed, _failed = dialog._save_submit.call_args.args
    dialog._fields[0].value = "999"  # Queued persistence must use captured input.
    task()
    dialog._controller.save.assert_called_once_with(dialog._draft, 10.5, 120, 8)
    completed(None)
    assert dialog._closed and not dialog._saving


def test_invalid_input_stops_preview_without_saving_or_playing() -> None:
    dialog = dialog_double()
    dialog._fields[0].value = "unvollständig"
    PlaylistCueDialog._values_changed(dialog)
    dialog._controller.preview.stop.assert_called_once()
    assert "gültige Zahl" in dialog._error.options["text"]
    PlaylistCueDialog._save(dialog)
    dialog._save_submit.assert_not_called()


@pytest.mark.parametrize("message", ["Eintrag wurde geändert", "Datenbank nicht verfügbar"])
def test_failed_save_keeps_draft_for_correction(message: str) -> None:
    dialog = dialog_double()
    PlaylistCueDialog._save(dialog)
    _task, _completed, failed = dialog._save_submit.call_args.args
    failed(ValueError(message))
    assert not dialog._closed and not dialog._saving
    assert dialog._error.options["text"] == message
    assert dialog._save_button.options["state"] == "normal"


@pytest.mark.parametrize(
    "seconds, expected", [(0, "0:00.000"), (42.125, "0:42.125"), (105.375, "1:45.375")]
)
def test_time_display(seconds: float, expected: str) -> None:
    assert PlaylistCueDialog._format_time(seconds) == expected


def test_late_load_result_after_cancel_is_ignored() -> None:
    dialog = dialog_double()
    dialog._closed = True
    PlaylistCueDialog._loaded(cast(PlaylistCueDialog, dialog), dialog._draft)
    assert dialog._closed


@pytest.mark.parametrize(
    "width,height,scale", [(1366, 768, 1.25), (1920, 1080, 1.0), (1920, 1080, 1.25)]
)
def test_dialog_primary_actions_fit_simulated_display_matrix(
    width: int, height: int, scale: float, tmp_path: Path
) -> None:
    """Render real widgets in simulated work areas; this is not physical DPI acceptance."""
    # Keep native Tk finalizers out of the parent process's later audio worker threads.
    project = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    environment["TEMP"] = environment["TMP"] = str(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.test_playlist_cue_dialog import assert_rendered_layout; "
            f"assert_rendered_layout({width}, {height}, {scale})",
        ],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def assert_rendered_layout(width: int, height: int, scale: float) -> None:
    """Run only in the isolated native-Tk child process."""
    import customtkinter as ctk

    from party_player.ui import playlist_cue_dialog

    # Keep monitor selection deterministic without modifying the user's screen settings.
    work_area = Rect(0, 0, width, height - 40)
    displays = DisplaySnapshot(
        (MonitorGeometry(Rect(0, 0, width, height), work_area, scale, True),),
        WindowInsets(8, 31, 8, 8),
    )

    def apply_geometry(dialog: Any, _parent: Any, **options: Any) -> None:
        resolved = resolve_child_window_geometry(
            StoredWindowGeometry(900, 600, 0, 0, scale),
            displays,
            preferred_size=options["preferred_size"],
            standard_minimum=options["minimum_size"],
        )
        dialog.geometry(f"{resolved.width}x{resolved.height}+0+0")

    playlist_cue_dialog.apply_responsive_dialog_geometry = apply_geometry
    root = ctk.CTk()
    root.withdraw()
    root.attributes("-alpha", 0.0)
    ctk.set_widget_scaling(scale)
    ctk.set_window_scaling(1.0)
    double = dialog_double()

    def submit(
        _task: Callable[[], object],
        completed: Callable[[object], None],
        _failed: Callable[[Exception], None],
    ) -> bool:
        completed(double._draft)
        return True

    dialog = None
    try:
        dialog = PlaylistCueDialog(root, double._controller, 1, 1, submit, double._save_submit)
        dialog.attributes("-alpha", 0.0)
        root.deiconify()
        dialog.deiconify()
        root.update()
        dialog.update_idletasks()
        for button in (dialog._cancel, dialog._save_button):
            assert button.winfo_ismapped()
            assert button.winfo_y() >= 0
            assert button.winfo_width() >= 100
            assert button.winfo_rootx() >= dialog.winfo_rootx()
            assert (
                button.winfo_rootx() + button.winfo_width()
                <= dialog.winfo_rootx() + dialog.winfo_width()
            )
            assert (
                button.winfo_rooty() + button.winfo_height()
                <= dialog.winfo_rooty() + dialog.winfo_height()
            )
        # A long form may scroll vertically, but must never need horizontal scrolling.
        for field in dialog._fields:
            assert (
                field.winfo_rootx() + field.winfo_width()
                <= dialog.winfo_rootx() + dialog.winfo_width()
            )
        assert dialog.winfo_height() <= work_area.height
        assert dialog.grab_current() is dialog
        # The footer keeps its requested height when the form becomes scrollable.
        dialog.geometry("450x380")
        root.update()
        for button in (dialog._cancel, dialog._save_button):
            assert button.winfo_ismapped()
            assert (
                button.winfo_rooty() + button.winfo_height()
                <= dialog.winfo_rooty() + dialog.winfo_height()
            )
    finally:
        if dialog is not None:
            dialog._close()
        root.destroy()
        ctk.set_widget_scaling(1.0)
        ctk.set_window_scaling(1.0)


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows titlebar callbacks")
def test_native_playlist_opening_survives_delayed_titlebar_callbacks(tmp_path: Path) -> None:
    project = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    environment["TEMP"] = environment["TMP"] = str(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "from tests.test_playlist_cue_dialog import assert_native_playlist_opening; assert_native_playlist_opening()",
        ],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def create_native_playlist_view() -> tuple[Any, Any, Any]:
    """Use the production playlist, button callback, geometry and cue dialog on Windows.

    Only the data/audio boundary is replaced; no window method is patched and no
    caller maps, raises or repairs the cue window on its behalf.
    """
    import customtkinter as ctk

    root = MainWindow()
    root.title("DeckRelay – native Playlist-Cue-Prüfung")
    double = dialog_double()

    def submit(_task: Any, completed: Any, _failed: Any) -> bool:
        root.after(25, lambda: completed(double._draft))
        return True

    root._controller = Mock()
    root._controller.load_track_editor_view_model.side_effect = submit
    root._controller.submit_playlist_cue_save.side_effect = (
        lambda _task, completed, _failed: root.after(25, lambda: completed(None)) or True
    )
    root.bind_playlist_cue_controller(double._controller)
    root.show_playlist(
        SavedQueue(1, "Native Fensterprüfung", (double._draft.original,)), [double._draft.track]
    )
    playlist = next(child for child in root.winfo_children() if isinstance(child, ctk.CTkToplevel))

    def descendants(widget: Any) -> Any:
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    button = next(
        widget
        for widget in descendants(playlist)
        if isinstance(widget, ctk.CTkButton) and widget.cget("text") == "Cues …"
    )
    return root, playlist, button


def assert_native_playlist_opening() -> None:
    """Exercise real timers, ownership, stacking, close and reopen without UI repairs."""
    root, playlist, button = create_native_playlist_view()
    errors: list[object] = []
    root.report_callback_exception = lambda *error: errors.append(error)

    def settle(milliseconds: int) -> None:
        root.after(milliseconds, root.quit)
        root.mainloop()

    try:
        settle(300)
        previous = None
        for cycle in range(2):
            button.invoke()
            dialog = root._playlist_cue_dialog
            assert dialog is not previous
            trace = []
            dialog.bind(
                "<Unmap>",
                lambda event, trace=trace, owner=dialog: (
                    trace.append((owner.state(), owner._state_before_windows_set_titlebar_color))
                    if event.widget is owner
                    else None
                ),
                add="+",
            )
            # Cover both native 5/10 ms titlebar callbacks and later 200/1000 ms work.
            settle(1300)
            assert dialog.state() == "normal" and dialog.winfo_viewable(), (
                cycle,
                dialog.state(),
                trace,
            )
            assert str(dialog.transient()) == str(playlist)
            stack = tuple(map(str, root.tk.call("wm", "stackorder", root._w)))
            assert stack.index(str(dialog)) > stack.index(str(playlist)), stack
            assert dialog.grab_current() is dialog
            for action in (dialog._cancel, dialog._save_button):
                assert action.winfo_viewable()
                assert (
                    action.winfo_rooty() + action.winfo_height()
                    <= dialog.winfo_rooty() + dialog.winfo_height()
                )
            # A second request reuses the visible instance.
            button.invoke()
            assert root._playlist_cue_dialog is dialog
            (dialog._cancel if cycle == 0 else dialog._save_button).invoke()
            settle(100)
            assert not dialog.winfo_exists()
            assert root.grab_current() is None
            previous = dialog
        assert not errors, errors
    finally:
        root.destroy()
