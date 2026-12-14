"""Responsive editor for the cues of one playlist occurrence."""

from collections.abc import Callable
from typing import Any

import customtkinter as ctk  # type: ignore[import-untyped]

from party_player.controllers.playlist_cue_controller import PlaylistCueController, PlaylistCueDraft
from party_player.controllers.track_editor_controller import TrackEditorController
from party_player.ui.dialogs import CuePointDialog
from party_player.ui.responsive_dialog import (
    apply_responsive_dialog_geometry,
    bind_dialog_escape,
    release_dialog,
)


class PlaylistCueDialog(ctk.CTkToplevel):  # type: ignore[misc]
    """Keep edits local until Save; closing only stops this dialog's preview."""

    def __init__(
        self,
        parent: Any,
        controller: PlaylistCueController,
        playlist_id: int,
        entry_id: int,
        submit: Callable[
            [Callable[[], object], Callable[[object], None], Callable[[Exception], None]], bool
        ],
        save_submit: Callable[
            [Callable[[], object], Callable[[object], None], Callable[[Exception], None]], bool
        ],
    ) -> None:
        super().__init__(parent)
        # Native titlebar updates can process events during construction. Present
        # only the complete form, with its fixed action row outside the scroll area.
        self.withdraw()
        self._controller = controller
        self._submit = submit
        self._save_submit = save_submit
        self._draft: PlaylistCueDraft | None = None
        self._closed = False
        self._saving = False
        self._poll_after: str | None = None
        self._present_after: str | None = None
        self.title("Playlist-Cues bearbeiten")
        apply_responsive_dialog_geometry(
            self, parent, preferred_size=(680, 580), minimum_size=(450, 380)
        )
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._close)
        bind_dialog_escape(self, self._close)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        self._actions = ctk.CTkFrame(self, fg_color="transparent")
        self._actions.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="ew")
        self._actions.grid_columnconfigure((0, 1), weight=1)
        self._cancel = ctk.CTkButton(self._actions, text="Abbrechen", command=self._close)
        self._cancel.grid(row=0, column=0, padx=4, sticky="ew")
        self._save_button = ctk.CTkButton(
            self._actions, text="Speichern", command=self._save, state="disabled"
        )
        self._save_button.grid(row=0, column=1, padx=4, sticky="ew")
        content = ctk.CTkScrollableFrame(self)
        content.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        content.grid_columnconfigure(0, weight=1)
        self._identity = ctk.CTkLabel(
            content, text="Playlist-Eintrag wird geladen …", wraplength=400
        )
        self._identity.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        self._fields: list[ctk.CTkEntry] = []
        for row, label in enumerate(("Cue In", "Cue Out", "Überblenddauer"), start=1):
            frame = ctk.CTkFrame(content, fg_color="transparent")
            frame.grid(row=row, column=0, sticky="ew", padx=8, pady=4)
            frame.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(frame, text=f"{label} (Sekunden)", width=150, anchor="w").grid(
                row=0, column=0, padx=(0, 6)
            )
            entry = ctk.CTkEntry(frame)
            entry.grid(row=0, column=1, sticky="ew")
            entry.bind("<KeyRelease>", self._values_changed)
            self._fields.append(entry)
        ctk.CTkLabel(
            content,
            text="Leere Felder erben die Katalogwerte. Nur dieser Playlist-Eintrag wird geändert.",
            wraplength=400,
        ).grid(row=4, column=0, sticky="ew", padx=8, pady=8)
        positions = ctk.CTkFrame(content, fg_color="transparent")
        positions.grid(row=5, column=0, padx=8, pady=5, sticky="ew")
        positions.grid_columnconfigure((0, 1), weight=1)
        for column, label in enumerate(("Position als Cue In", "Position als Cue Out")):
            ctk.CTkButton(
                positions, text=label, command=lambda index=column: self._adopt_position(index)
            ).grid(row=0, column=column, padx=3, sticky="ew")
        self._time = ctk.CTkLabel(content, text="0:00.000 / 0:00.000")
        self._time.grid(row=6, column=0, padx=8, pady=4)
        self._position = ctk.CTkSlider(content, from_=0, to=1, command=self._seek)
        self._position.set(0)
        self._position.grid(row=7, column=0, padx=16, pady=6, sticky="ew")
        transport = ctk.CTkFrame(content, fg_color="transparent")
        transport.grid(row=8, column=0, padx=8, pady=5, sticky="ew")
        transport.grid_columnconfigure((0, 1), weight=1)
        self._play = ctk.CTkButton(transport, text="Play / Pause", command=self._play_pause)
        self._play.grid(row=0, column=0, padx=3, sticky="ew")
        ctk.CTkButton(transport, text="Stop", command=controller.preview.stop).grid(
            row=0, column=1, padx=3, sticky="ew"
        )
        self._status = ctk.CTkLabel(
            content, text="Vorhören nur ohne laufende Wiedergabe", wraplength=400
        )
        self._status.grid(row=9, column=0, padx=8, pady=6, sticky="ew")
        self._error = ctk.CTkLabel(content, text="", text_color="#ff8585", wraplength=400)
        self._error.grid(row=10, column=0, padx=8, pady=4, sticky="ew")
        self._play.configure(state="disabled")
        if not submit(lambda: controller.open(playlist_id, entry_id), self._loaded, self._failed):
            self._failed(RuntimeError("Playlist-Eintrag konnte nicht geladen werden."))
        self._present_after = self.after_idle(self._present)

    def _present(self) -> None:
        """Reserve the footer before mapping and keep this editor above its playlist."""
        self._present_after = None
        if self._closed:
            return
        self.update_idletasks()
        self.grid_rowconfigure(1, minsize=self._actions.winfo_reqheight())
        self.deiconify()
        self.lift()
        self.grab_set()
        self._fields[0].focus_set()

    def _loaded(self, result: object) -> None:
        if self._closed:
            return
        assert isinstance(result, PlaylistCueDraft)
        self._draft = result
        self._identity.configure(text=f"{result.track.artist} – {result.track.title}")
        entry = result.original
        for field, value in zip(self._fields, (entry.cue_in, entry.cue_out, entry.fade_duration)):
            CuePointDialog._replace(field, "" if value is None else f"{value:.3f}")
        self._position.configure(to=max(1.0, result.track.duration_seconds or 0.0))
        self._save_button.configure(state="normal")
        self._play.configure(state="normal")
        self._poll()

    def _values(self) -> tuple[float | None, float | None, float | None]:
        return (
            TrackEditorController.parse_optional_seconds(self._fields[0].get(), "Cue In"),
            TrackEditorController.parse_optional_seconds(self._fields[1].get(), "Cue Out"),
            TrackEditorController.parse_optional_seconds(self._fields[2].get(), "Überblenddauer"),
        )

    def _values_changed(self, _event: object = None) -> None:
        if self._draft is None or self._saving:
            return
        try:
            bounds = self._controller.bounds(self._draft, *self._values())
            self._controller.preview.configure(bounds)
            self._error.configure(text="")
        except (ValueError, RuntimeError) as exc:
            self._controller.preview.stop()
            self._error.configure(text=str(exc))

    def _play_pause(self) -> None:
        if self._draft is None or self._saving:
            return
        try:
            self._controller.play_pause(self._draft, *self._values())
            self._error.configure(text="")
        except (ValueError, RuntimeError) as exc:
            self._error.configure(text=str(exc))

    def _seek(self, value: float) -> None:
        try:
            self._controller.preview.seek(value)
        except RuntimeError as exc:
            self._error.configure(text=str(exc))

    def _adopt_position(self, index: int) -> None:
        CuePointDialog._replace(
            self._fields[index], f"{self._controller.preview.state.position:.3f}"
        )
        self._values_changed()

    def _poll(self) -> None:
        if self._closed:
            return
        state = self._controller.preview.state
        self._position.set(state.position)
        duration = self._draft.track.duration_seconds if self._draft is not None else 0.0
        self._time.configure(
            text=f"{self._format_time(state.position)} / {self._format_time(duration or 0)}"
        )
        self._status.configure(text=state.message)
        self._poll_after = self.after(100, self._poll)

    @staticmethod
    def _format_time(seconds: float) -> str:
        minutes, remainder = divmod(max(0.0, seconds), 60)
        return f"{int(minutes)}:{remainder:06.3f}"

    def _save(self) -> None:
        if self._draft is None or self._saving:
            return
        try:
            values = self._values()
            self._controller.bounds(self._draft, *values)
        except ValueError as exc:
            self._failed(exc)
            return
        draft = self._draft
        self._saving = True
        self._controller.preview.stop()
        self._save_button.configure(state="disabled")
        self._cancel.configure(state="disabled")
        self._play.configure(state="disabled")
        for field in self._fields:
            field.configure(state="disabled")
        if not self._save_submit(
            lambda: self._controller.save(draft, *values), self._saved, self._failed
        ):
            self._failed(RuntimeError("Speichern konnte nicht gestartet werden."))

    def _saved(self, _result: object) -> None:
        self._saving = False
        self._close()

    def _failed(self, error: Exception) -> None:
        if self._closed:
            return
        self._saving = False
        self._error.configure(text=str(error))
        self._save_button.configure(state="normal" if self._draft is not None else "disabled")
        self._play.configure(state="normal" if self._draft is not None else "disabled")
        self._cancel.configure(state="normal")
        for field in self._fields:
            field.configure(state="normal")

    def _close(self) -> None:
        if self._closed or self._saving:
            return
        self._closed = True
        self._controller.preview.stop()
        if self._poll_after is not None:
            self.after_cancel(self._poll_after)
        if self._present_after is not None:
            self.after_cancel(self._present_after)
        release_dialog(self)
        self.destroy()
