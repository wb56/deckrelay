"""Independent, guarded cue audition; all backend access belongs to its worker."""

from collections.abc import Callable
from dataclasses import dataclass
import logging
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Lock
from time import monotonic

from party_player.audio.base import AudioBackend
from party_player.bounded_executor import BoundedThreadPoolExecutor


@dataclass(frozen=True, slots=True)
class PreviewBounds:
    cue_in: float
    cue_out: float
    fade_duration: float


@dataclass(frozen=True, slots=True)
class CuePreviewState:
    position: float = 0.0
    playing: bool = False
    paused: bool = False
    message: str = "Bereit zum Vorhören"


class CuePreviewPlayer:
    """Worker-owned player. The guard observes playback; it never commands a deck."""

    def __init__(
        self, factory: Callable[[], AudioBackend], playback_active: Callable[[], bool]
    ) -> None:
        self._factory = factory
        self._playback_active = playback_active
        self._backend: AudioBackend | None = None
        self._path: Path | None = None
        self._bounds = PreviewBounds(0.0, 0.0, 0.0)
        self._seek_position: float | None = None
        self._pending_position: float | None = None
        self._seek_deadline = 0.0
        self.state = CuePreviewState()

    def configure(self, bounds: PreviewBounds) -> None:
        self._bounds = bounds

    def toggle(self, path: Path, bounds: PreviewBounds) -> None:
        self.configure(bounds)
        if self._playback_active():
            self.stop("Vorhören gesperrt: Es läuft eine Wiedergabe.")
            return
        if self.state.playing:
            assert self._backend is not None
            self._backend.pause()
            self.state = CuePreviewState(self._backend.get_position(), False, True, "Pausiert")
            return
        seek_position = self._seek_position
        if self._backend is None or self._path != path:
            self.stop()
            self._backend = self._factory()
            self._backend.load(path)
            self._path = path
        backend = self._backend
        position = self.state.position if self.state.paused else bounds.cue_in
        if seek_position is not None:
            position, self._seek_position = seek_position, None
        position = min(max(0.0, position), bounds.cue_out)
        # Loading can block: recheck immediately before the first audible command.
        if self._playback_active():
            self.stop("Vorhören gesperrt: Es läuft eine Wiedergabe.")
            return
        backend.set_volume(0.0)
        if self.state.paused:
            backend.resume()
        else:
            backend.play()
        backend.seek(position)
        self._pending_position = position
        self._seek_deadline = monotonic() + 3.0
        self.state = CuePreviewState(position, True, False, "Vorhören")
        self.tick()

    def seek(self, position: float) -> None:
        if self._backend is None:
            self._seek_position = max(0.0, position)
            self.state = CuePreviewState(self._seek_position, message="Vorhörposition gewählt")
            return
        self._backend.seek(max(0.0, position))
        self._backend.set_volume(0.0)
        self._pending_position = max(0.0, position)
        self._seek_deadline = monotonic() + 3.0
        self.state = CuePreviewState(
            max(0.0, position), self.state.playing, self.state.paused, self.state.message
        )

    def tick(self) -> None:
        if self._backend is None:
            return
        if self._playback_active():
            self.stop("Vorhören beendet: Eine Wiedergabe wurde gestartet.")
            return
        position = self._backend.get_position()
        if self._pending_position is not None:
            if abs(position - self._pending_position) <= 0.25:
                self._pending_position = None
            elif monotonic() >= self._seek_deadline:
                self.stop("Vorhörposition konnte nicht erreicht werden.")
                return
            else:
                self._backend.set_volume(0.0)
                return
        if self.state.playing and (position >= self._bounds.cue_out or self._backend.is_finished()):
            self.stop("Cue Out erreicht")
            return
        if self.state.playing:
            remaining = max(0.0, self._bounds.cue_out - position)
            fade = self._bounds.fade_duration
            self._backend.set_volume(0.5 * min(1.0, remaining / fade) if fade > 0 else 0.5)
        self.state = CuePreviewState(
            position, self.state.playing, self.state.paused, self.state.message
        )

    def stop(self, message: str = "Vorhören gestoppt") -> None:
        backend, self._backend = self._backend, None
        self._path = None
        self._seek_position = None
        self._pending_position = None
        self.state = CuePreviewState(self._bounds.cue_in, message=message)
        if backend is not None:
            try:
                backend.stop()
            finally:
                backend.close()


class CuePreviewWorker:
    """Bounded command mailbox and immutable snapshots, with priority stop/close."""

    def __init__(
        self, factory: Callable[[], AudioBackend], playback_active: Callable[[], bool]
    ) -> None:
        self._commands: Queue[tuple[int, Callable[[], None]]] = Queue(maxsize=8)
        self._stop = Event()
        self._closed = Event()
        self._player = CuePreviewPlayer(
            factory,
            lambda: self._stop.is_set() or self._closed.is_set() or playback_active(),
        )
        self._lock = Lock()
        self._generation = 0
        self._state = CuePreviewState()
        self._executor = BoundedThreadPoolExecutor(
            max_workers=1, maximum_pending=1, thread_name_prefix="playlist-cue-preview"
        )
        self._started = False

    @property
    def state(self) -> CuePreviewState:
        with self._lock:
            return self._state

    def toggle(self, path: Path, bounds: PreviewBounds) -> None:
        self._send(lambda: self._player.toggle(path, bounds))

    def configure(self, bounds: PreviewBounds) -> None:
        self._send(lambda: self._player.configure(bounds))

    def seek(self, position: float) -> None:
        self._send(lambda: self._player.seek(position))

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
            self._stop.set()

    def close(self) -> None:
        self._closed.set()
        self._stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _send(self, command: Callable[[], None]) -> None:
        if self._closed.is_set():
            raise RuntimeError("Vorhörplayer ist geschlossen")
        if not self._started:
            self._started = True
            self._executor.submit(self._run)
        try:
            with self._lock:
                self._commands.put_nowait((self._generation, command))
        except Full as exc:
            raise RuntimeError("Vorhörplayer ist beschäftigt. Bitte kurz warten.") from exc

    def _run(self) -> None:
        try:
            while not self._closed.is_set():
                try:
                    if self._stop.is_set():
                        self._player.stop()
                        self._stop.clear()
                    try:
                        generation, command = self._commands.get(timeout=0.03)
                    except Empty:
                        command = None
                        generation = -1
                    if command is not None and generation == self._generation:
                        command()
                    self._player.tick()
                except Exception:
                    logging.getLogger(__name__).exception("Playlist cue preview failed")
                    self._player.stop("Vorhören fehlgeschlagen. Bitte Datei und Audio prüfen.")
                with self._lock:
                    self._state = self._player.state
        finally:
            self._player.stop()
