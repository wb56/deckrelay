"""Queue cue commands, cancellation and real Tk layout in simulated work areas."""

from collections.abc import Callable
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from party_player.audio.cue_preview import CuePreviewState, PreviewBounds
from party_player.controllers.queue_cue_controller import QueueCueDraft
from party_player.models import Track
from party_player.ui.queue_cue_dialog import QueueCueDialog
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


def dialog_double() -> Any:
    preview = Mock()
    preview.preview.state = CuePreviewState(42.125, True)
    preview.bounds.return_value = PreviewBounds(10, 110, 6)
    dialog = SimpleNamespace(
        _controller=Mock(),
        _preview_controller=preview,
        _queue_id=42,
        _draft=QueueCueDraft(
            42, Track(1, "simulated.mp3", "Test", "", "", 120), PreviewBounds(2, 110, 6)
        ),
        _closed=False,
        _poll_after="poll-id",
        _cue_in=Field("10,5"),
        _cue_out=Field("110"),
        _fade=Field("6"),
        _error=Field(),
        _status=Field(),
        _time=Field(),
        _position=Mock(),
        _preview_controls=[],
        after=Mock(return_value="next-poll"),
        after_cancel=Mock(),
        destroy=Mock(),
        grab_current=lambda: None,
        _show_effective=Mock(),
    )
    for name in ("_values", "_values_changed", "_failed", "_close", "_poll"):
        setattr(dialog, name, getattr(QueueCueDialog, name).__get__(dialog))
    dialog._replace = QueueCueDialog._replace
    dialog._format_time = QueueCueDialog._format_time
    return dialog


def test_position_transfer_uses_preview_not_decks_and_does_not_save() -> None:
    dialog = dialog_double()
    QueueCueDialog._adopt_position(dialog, 0)
    assert dialog._cue_in.get() == "42.125"
    assert dialog._cue_out.get() == "110"
    dialog._preview_controller.preview.state = CuePreviewState(98.765, paused=True)
    QueueCueDialog._adopt_position(dialog, 1)
    assert dialog._cue_out.get() == "98.765"
    dialog._controller.save_queue_cues.assert_not_called()
    dialog._preview_controller.preview.configure.assert_called()


def test_play_seek_and_poll_use_preview_and_unsaved_fields() -> None:
    dialog = dialog_double()
    QueueCueDialog._play_pause(dialog)
    dialog._preview_controller.play_pause.assert_called_once_with(dialog._draft, 10.5, 110, 6)
    QueueCueDialog._seek(dialog, 34.567)
    dialog._preview_controller.preview.seek.assert_called_once_with(34.567)
    QueueCueDialog._poll(dialog)
    assert dialog._time.options["text"] == "0:42.125 / 2:00.000"
    dialog._position.set.assert_called_once_with(42.125)
    assert dialog._poll_after == "next-poll"


def test_save_stops_preview_and_writes_only_selected_queue_id() -> None:
    dialog = dialog_double()
    QueueCueDialog._save(dialog)
    dialog._controller.save_queue_cues.assert_called_once_with(42, 10.5, 110, 6)
    dialog._preview_controller.preview.stop.assert_called()
    assert dialog._closed
    dialog.destroy.assert_called_once()


def test_cancel_stops_preview_and_poll_without_saving_or_closing_shared_worker() -> None:
    dialog = dialog_double()
    QueueCueDialog._close(dialog)
    dialog._preview_controller.preview.stop.assert_called_once()
    dialog._preview_controller.preview.close.assert_not_called()
    dialog._controller.save_queue_cues.assert_not_called()
    dialog.after_cancel.assert_called_once_with("poll-id")
    dialog.destroy.assert_called_once()
    QueueCueDialog._close(dialog)
    dialog.destroy.assert_called_once()


def test_invalid_input_stops_audition_without_playing_or_saving() -> None:
    dialog = dialog_double()
    dialog._cue_in.value = "invalid"
    QueueCueDialog._values_changed(dialog)
    QueueCueDialog._play_pause(dialog)
    dialog._preview_controller.play_pause.assert_not_called()
    dialog._preview_controller.preview.stop.assert_called()
    dialog._controller.save_queue_cues.assert_not_called()
    assert "gültige Zahl" in str(dialog._error.options["text"])


def test_rejected_running_queue_edit_stays_open() -> None:
    dialog = dialog_double()
    dialog._controller.save_queue_cues.side_effect = ValueError("Änderung nicht bestätigt")
    QueueCueDialog._save(dialog)
    dialog.destroy.assert_not_called()
    assert not dialog._closed
    assert dialog._error.options["text"] == "Änderung nicht bestätigt"


def test_async_load_result_after_cancel_does_not_restart_polling() -> None:
    dialog = dialog_double()
    dialog._closed = True
    QueueCueDialog._loaded(dialog, dialog._draft)
    dialog.after.assert_not_called()
    dialog._position.configure.assert_not_called()


def test_loaded_queue_prepares_its_own_cue_in_without_reusing_previous_preview_position() -> None:
    dialog = dialog_double()
    dialog._preview_controller.preview.state = CuePreviewState(98.765)
    QueueCueDialog._loaded(dialog, dialog._draft)
    dialog._preview_controller.bounds.assert_called_once_with(dialog._draft, 10.5, 110, 6)
    dialog._preview_controller.preview.configure.assert_called_once_with(PreviewBounds(10, 110, 6))
    dialog._preview_controller.preview.seek.assert_called_once_with(10)
    dialog._preview_controller.play_pause.assert_not_called()


def test_queue_dialog_creation_is_reserved_and_reuses_open_dialog(monkeypatch: Any) -> None:
    view = SimpleNamespace(
        _controller=Mock(),
        _queue_cue_controller=Mock(),
        _queue_cue_dialog=None,
        _queue_cue_opening=False,
    )
    created = []

    def create(*args: object, **kwargs: object) -> Mock:
        created.append((args, kwargs))
        MainWindow._edit_queue_cues(view, 42)
        return Mock()

    monkeypatch.setattr(main_window, "QueueCueDialog", create)
    MainWindow._edit_queue_cues(view, 42)
    MainWindow._edit_queue_cues(view, 42)
    assert len(created) == 1
    assert created[0][1]["preview_controller"] is view._queue_cue_controller
    view._queue_cue_dialog.lift.assert_called_once()


@pytest.mark.parametrize(
    "width,height,scale", [(1366, 768, 1.25), (1920, 1080, 1.0), (1920, 1080, 1.25)]
)
def test_queue_dialog_fits_simulated_work_areas_and_monitor_change(
    width: int, height: int, scale: float, tmp_path: Path
) -> None:
    """Use native widgets with simulated monitor geometry, not physical DPI acceptance."""
    project = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    environment["TEMP"] = environment["TMP"] = str(tmp_path)
    # Normalize only a test-local copy of the known Windows Tcl installation quirk.
    tcl = Path(sys.base_prefix) / "tcl/tcl8.6"
    if tcl.is_dir():
        copied = tmp_path / "tcl8.6"
        shutil.copytree(tcl, copied)
        init = copied / "init.tcl"
        init.write_bytes(init.read_bytes().replace(b"\r\r\n", b"\r\n"))
        environment["TCL_LIBRARY"] = str(copied)
        environment["TK_LIBRARY"] = str(Path(sys.base_prefix) / "tcl/tk8.6")
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "from tests.test_queue_cue_dialog import assert_rendered_layout; "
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
    """Render on the Tk main thread inside an isolated child process."""
    import customtkinter as ctk
    from party_player.ui import queue_cue_dialog

    work_area = Rect(0, 0, width, height - 40)
    snapshot = DisplaySnapshot(
        (MonitorGeometry(Rect(0, 0, width, height), work_area, scale, True),),
        WindowInsets(8, 31, 8, 8),
    )

    def geometry(dialog: Any, _parent: Any, **options: Any) -> None:
        resolved = resolve_child_window_geometry(
            StoredWindowGeometry(900, 600, 2500, 1200, scale),
            snapshot,
            preferred_size=options["preferred_size"],
            standard_minimum=options["minimum_size"],
        )
        dialog.geometry(f"{resolved.width}x{resolved.height}+0+0")

    queue_cue_dialog.apply_responsive_dialog_geometry = geometry
    root = ctk.CTk()
    root.attributes("-alpha", 0.0)
    ctk.set_widget_scaling(scale)
    ctk.set_window_scaling(1.0)
    double = dialog_double()
    double._controller.queue_cue_state.return_value = SimpleNamespace(
        title="Queue-Titel",
        cue_in_override=10.5,
        cue_out_override=110,
        fade_duration_override=6,
        resolved=SimpleNamespace(
            cue_in=10.5, cue_out=110, crossfade_start=104, fade_duration=6, warning=""
        ),
    )

    def submit(
        _task: Callable[[], object],
        done: Callable[[object], None],
        _failed: Callable[[Exception], None],
    ) -> bool:
        done(double._draft)
        return True

    dialog = None
    try:
        dialog = QueueCueDialog(
            root,
            double._controller,
            42,
            preview_controller=double._preview_controller,
            submit=submit,
        )
        dialog.attributes("-alpha", 0.0)
        root.update()
        assert dialog.winfo_height() <= work_area.height - 39
        assert dialog.grab_current() is dialog
        for size in (None, "450x380"):
            if size:
                dialog.geometry(size)
                root.update()
            for button in (dialog._cancel, dialog._save_button):
                assert button.winfo_ismapped()
                assert button.winfo_width() >= 100
                assert (
                    button.winfo_rooty() + button.winfo_height()
                    <= dialog.winfo_rooty() + dialog.winfo_height()
                )
            canvas = dialog._content._parent_canvas
            controls = [
                dialog._cue_in,
                dialog._cue_out,
                dialog._fade,
                dialog._play,
                dialog._stop,
                dialog._position,
                *dialog._adopt_buttons,
                *dialog._queue_actions,
            ]
            for control in controls:
                canvas.yview_moveto(control.winfo_y() / max(1, dialog._content.winfo_reqheight()))
                root.update()
                assert control.winfo_rootx() >= dialog.winfo_rootx()
                assert (
                    control.winfo_rootx() + control.winfo_width()
                    <= dialog.winfo_rootx() + dialog.winfo_width()
                )
                assert control.winfo_rooty() >= canvas.winfo_rooty() - 1
                assert (
                    control.winfo_rooty() + control.winfo_height()
                    <= canvas.winfo_rooty() + canvas.winfo_height() + 1
                )
        # Re-clamp saved geometry from a different work area; no system display setting changes.
        geometry(dialog, root, preferred_size=(680, 650), minimum_size=(450, 380))
        root.update()
        assert dialog.winfo_height() <= work_area.height - 39
        assert dialog._cancel.winfo_ismapped() and dialog._save_button.winfo_ismapped()
    finally:
        if dialog is not None:
            dialog._close()
        root.destroy()
