"""Queue-occurrence cue editing and independent, guarded audition."""

from collections.abc import Callable
from typing import Any

import customtkinter as ctk  # type: ignore[import-untyped]

from party_player.controllers.main_controller import MainController
from party_player.controllers.queue_cue_controller import QueueCueController, QueueCueDraft
from party_player.controllers.track_editor_controller import TrackEditorController
from party_player.ui.responsive_dialog import (
    apply_responsive_dialog_geometry,
    bind_dialog_escape,
    release_dialog,
)


class QueueCueDialog(ctk.CTkToplevel):  # type: ignore[misc]
    """Keep typed edits local; existing explicit queue actions retain their behavior."""

    def __init__(
        self,
        parent: Any,
        controller: MainController,
        queue_id: int,
        *,
        preview_controller: QueueCueController,
        submit: Callable[
            [Callable[[], object], Callable[[object], None], Callable[[Exception], None]], bool
        ],
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._queue_id = queue_id
        self._preview_controller = preview_controller
        self._preview_controller.preview.stop()
        self._draft: QueueCueDraft | None = None
        self._closed = False
        self._poll_after: str | None = None
        state = controller.queue_cue_state(queue_id)
        self.title("Queue-Cues bearbeiten")
        apply_responsive_dialog_geometry(
            self, parent, preferred_size=(680, 650), minimum_size=(450, 380)
        )
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._close)
        bind_dialog_escape(self, self._close)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._actions = ctk.CTkFrame(self, fg_color="transparent")
        self._actions.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="ew")
        self._actions.grid_columnconfigure((0, 1), weight=1)
        self._cancel = ctk.CTkButton(self._actions, text="Abbrechen", command=self._close)
        self._cancel.grid(row=0, column=0, padx=4, sticky="ew")
        self._save_button = ctk.CTkButton(self._actions, text="Speichern", command=self._save)
        self._save_button.grid(row=0, column=1, padx=4, sticky="ew")
        self._content = ctk.CTkScrollableFrame(self)
        self._content.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        self._content.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkLabel(self._content, text=state.title, wraplength=380).grid(
            row=0, column=0, columnspan=2, padx=8, pady=8, sticky="ew"
        )
        self._cue_in = self._field(1, "Cue In", state.cue_in_override)
        self._cue_out = self._field(2, "Cue Out", state.cue_out_override)
        self._fade = self._field(3, "Überblenddauer", state.fade_duration_override)
        self._effective = ctk.CTkLabel(self._content, text="", justify="left", wraplength=380)
        self._effective.grid(row=4, column=0, columnspan=2, padx=8, pady=8, sticky="ew")
        self._show_effective(state)
        self._time = ctk.CTkLabel(self._content, text="0:00.000 / 0:00.000")
        self._time.grid(row=5, column=0, columnspan=2, padx=8, pady=4)
        self._position = ctk.CTkSlider(self._content, from_=0, to=1, command=self._seek)
        self._position.set(0)
        self._position.grid(row=6, column=0, columnspan=2, padx=16, pady=6, sticky="ew")
        self._play = ctk.CTkButton(self._content, text="Play / Pause", command=self._play_pause)
        self._play.grid(row=7, column=0, padx=4, pady=4, sticky="ew")
        self._stop = ctk.CTkButton(
            self._content, text="Stop", command=self._preview_controller.preview.stop
        )
        self._stop.grid(row=7, column=1, padx=4, pady=4, sticky="ew")
        self._adopt_buttons = []
        for column, label in enumerate(("Position als Cue In", "Position als Cue Out")):
            button = ctk.CTkButton(
                self._content, text=label, command=lambda index=column: self._adopt_position(index)
            )
            button.grid(row=8, column=column, padx=4, pady=4, sticky="ew")
            self._adopt_buttons.append(button)
        self._status = ctk.CTkLabel(
            self._content, text="Vorhören wird vorbereitet …", wraplength=380
        )
        self._status.grid(row=9, column=0, columnspan=2, padx=8, pady=6, sticky="ew")
        self._queue_actions = []
        for row, label, command in (
            (10, "Titelwerte übernehmen", self._adopt_title_values),
            (11, "Queue-Werte zurücksetzen", self._reset_queue_values),
            (12, "Sichere Standardwerte", self._use_safe_defaults),
        ):
            button = ctk.CTkButton(self._content, text=label, command=command)
            button.grid(row=row, column=0, columnspan=2, padx=8, pady=3, sticky="ew")
            self._queue_actions.append(button)
        self._error = ctk.CTkLabel(self._content, text="", text_color="#ff8585", wraplength=380)
        self._error.grid(row=13, column=0, columnspan=2, padx=8, pady=4, sticky="ew")
        self._preview_controls = [self._play, self._position, *self._adopt_buttons]
        for control in self._preview_controls:
            control.configure(state="disabled")
        if not submit(lambda: preview_controller.open(queue_id), self._loaded, self._failed):
            self._failed(RuntimeError("Vorhören konnte nicht vorbereitet werden."))
        self.update_idletasks()
        self.grid_rowconfigure(1, minsize=self._actions.winfo_reqheight())
        self.lift()
        self.grab_set()
        self._cue_in.focus_set()

    def _field(self, row: int, label: str, value: float | None) -> ctk.CTkEntry:
        ctk.CTkLabel(self._content, text=f"{label} (s):").grid(
            row=row, column=0, padx=8, pady=4, sticky="w"
        )
        entry = ctk.CTkEntry(self._content)
        entry.grid(row=row, column=1, padx=8, pady=4, sticky="ew")
        if value is not None:
            entry.insert(0, f"{value:.3f}")
        entry.bind("<KeyRelease>", self._values_changed)
        return entry

    @staticmethod
    def _replace(entry: ctk.CTkEntry, value: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, value)

    def _values(self) -> tuple[float | None, float | None, float | None]:
        return (
            TrackEditorController.parse_optional_seconds(self._cue_in.get(), "Cue In"),
            TrackEditorController.parse_optional_seconds(self._cue_out.get(), "Cue Out"),
            TrackEditorController.parse_optional_seconds(self._fade.get(), "Überblenddauer"),
        )

    def _loaded(self, result: object) -> None:
        if self._closed:
            return
        assert isinstance(result, QueueCueDraft) and result.queue_id == self._queue_id
        self._draft = result
        self._position.configure(to=max(1.0, result.track.duration_seconds or 0.0))
        for control in self._preview_controls:
            control.configure(state="normal")
        try:
            bounds = self._preview_controller.bounds(result, *self._values())
            self._preview_controller.preview.configure(bounds)
            self._preview_controller.preview.seek(bounds.cue_in)
        except (ValueError, RuntimeError) as exc:
            self._failed(exc)
        self._poll()

    def _failed(self, error: Exception) -> None:
        if not self._closed:
            self._error.configure(text=str(error))

    def _values_changed(self, _event: object = None) -> None:
        if self._draft is None or self._closed:
            return
        try:
            bounds = self._preview_controller.bounds(self._draft, *self._values())
            self._preview_controller.preview.configure(bounds)
            self._error.configure(text="")
        except (ValueError, RuntimeError) as exc:
            self._preview_controller.preview.stop()
            self._failed(exc)

    def _play_pause(self) -> None:
        if self._draft is None or self._closed:
            return
        try:
            self._preview_controller.play_pause(self._draft, *self._values())
            self._error.configure(text="")
        except (ValueError, RuntimeError) as exc:
            self._preview_controller.preview.stop()
            self._failed(exc)

    def _seek(self, value: float) -> None:
        try:
            self._preview_controller.preview.seek(value)
        except RuntimeError as exc:
            self._failed(exc)

    def _adopt_position(self, index: int) -> None:
        if self._draft is None or self._closed:
            return
        entry = self._cue_in if index == 0 else self._cue_out
        self._replace(entry, f"{self._preview_controller.preview.state.position:.3f}")
        self._values_changed()

    @staticmethod
    def _format_time(seconds: float) -> str:
        minutes, remainder = divmod(max(0.0, seconds), 60)
        return f"{int(minutes)}:{remainder:06.3f}"

    def _poll(self) -> None:
        if self._closed:
            return
        state = self._preview_controller.preview.state
        self._position.set(state.position)
        duration = self._draft.track.duration_seconds if self._draft is not None else 0.0
        self._time.configure(
            text=f"{self._format_time(state.position)} / {self._format_time(duration or 0)}"
        )
        self._status.configure(text=state.message)
        self._poll_after = self.after(100, self._poll)

    def _save(self) -> None:
        self._preview_controller.preview.stop()
        try:
            state = self._controller.save_queue_cues(self._queue_id, *self._values())
        except ValueError as exc:
            self._error.configure(text=str(exc))
            return
        self._show_effective(state)
        self._close()

    def _show_effective(self, state: Any) -> None:
        resolved = state.resolved
        warning = f"\n⚠ {resolved.warning}" if resolved.warning else ""
        self._effective.configure(
            text=(
                f"Wirksam: {resolved.cue_in:.2f} s → {resolved.cue_out:.2f} s\n"
                f"Überblendung ab {resolved.crossfade_start:.2f} s "
                f"({resolved.fade_duration:.2f} s)\n"
                "Leere Felder erben weiterhin die aktuellen Titelwerte."
                f"{warning}"
            )
        )

    def _adopt_title_values(self) -> None:
        self._preview_controller.preview.stop()
        try:
            state = self._controller.adopt_title_cues_for_queue(self._queue_id)
        except ValueError as exc:
            self._error.configure(text=str(exc))
            return
        self._replace_fields(state)

    def _reset_queue_values(self) -> None:
        self._preview_controller.preview.stop()
        try:
            state = self._controller.reset_queue_cues(self._queue_id)
        except ValueError as exc:
            self._error.configure(text=str(exc))
            return
        self._replace_fields(state)

    def _use_safe_defaults(self) -> None:
        state = self._controller.queue_cue_state(self._queue_id)
        resolved = state.resolved
        for entry, value in (
            (self._cue_in, resolved.cue_in),
            (self._cue_out, resolved.cue_out),
            (self._fade, resolved.fade_duration),
        ):
            self._replace(entry, f"{value:.3f}")
        self._values_changed()
        self._error.configure(
            text="Sichere Werte eingesetzt. Zum dauerhaften Übernehmen noch speichern."
        )

    def _replace_fields(self, state: Any) -> None:
        for entry, value in (
            (self._cue_in, state.cue_in_override),
            (self._cue_out, state.cue_out_override),
            (self._fade, state.fade_duration_override),
        ):
            self._replace(entry, "" if value is None else f"{value:.3f}")
        self._values_changed()
        self._error.configure(text="")
        self._show_effective(state)

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._preview_controller.preview.stop()
        if self._poll_after is not None:
            self.after_cancel(self._poll_after)
        release_dialog(self)
        self.destroy()
