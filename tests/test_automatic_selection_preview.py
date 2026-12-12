"""State-neutral multi-step automatic-selection preview tests."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
import random
import sqlite3
from threading import Event, Thread

import pytest

from party_player.automatic_selection import AutomaticSelectionHistory, AutomaticSelectionService
from party_player.models import Track
from party_player.metadata_rules import MetadataReviewStatus, MetadataSource
from party_player.repositories.track_repository import TrackRepository
from party_player.repetition_policy import PersistentRepetitionService
from party_player.selection_preview import SelectionPreviewCompletion
from party_player.selection_decision import CandidateDecisionCategory, SelectionOutcome
from party_player.selection_continuity import (
    BPM_CONTINUITY_RULE_ID,
    ENERGY_CONTINUITY_RULE_ID,
    GENRE_DIVERSITY_RULE_ID,
    MOOD_CONTINUITY_RULE_ID,
    ContinuityRuleSetting,
    SelectionContinuitySettings,
)
from party_player.selection_metadata import (
    SelectionMetadataCatalogSnapshot,
    missing_metadata_snapshot,
    selection_metadata_terms,
    selection_metadata_value,
)
from party_player.track_selection import RepetitionService, SelectionDecision, TrackSelectionService
from party_player.track_suitability import (
    TrackSuitability,
    TrackSuitabilityService,
    TrackSuitabilityStatus,
)


def _track(track_id: int, artist: str = "Artist") -> Track:
    return Track(track_id, f"ignored-{track_id}.mp3", f"Track {track_id}", artist, "", 180.0)


@dataclass
class _Tracks:
    values: tuple[Track, ...]
    calls: int = 0

    def automatic_candidates(self) -> list[Track]:
        self.calls += 1
        return list(self.values)


@dataclass
class _HistorySnapshot:
    counts: dict[int, int]
    recent: list[int]

    def play_counts(self) -> dict[int, int]:
        return dict(self.counts)

    def recent_track_ids(self, limit: int) -> set[int]:
        return set(self.recent[:limit])

    def record_played(self, track: Track) -> None:
        self.counts[track.id] = self.counts.get(track.id, 0) + 1
        self.recent.insert(0, track.id)


@dataclass
class _History:
    counts: dict[int, int]
    recent: list[int]
    snapshot_calls: int = 0

    def play_counts(self) -> dict[int, int]:
        return dict(self.counts)

    def recent_track_ids(self, limit: int) -> set[int]:
        return set(self.recent[:limit])

    def preview_snapshot(self) -> _HistorySnapshot:
        self.snapshot_calls += 1
        return _HistorySnapshot(dict(self.counts), list(self.recent))


def test_preview_is_repeatable_and_does_not_change_real_selection() -> None:
    tracks = _Tracks((_track(1, "A"), _track(2, "B"), _track(3, "C")))
    history = _History({}, [])
    selector = AutomaticSelectionService(
        tracks, history, recent_track_limit=0, randomizer=random.Random(37)
    )
    rules = TrackSelectionService()

    first = selector.preview(rules, 3)
    second = selector.preview(rules, 3)
    real = selector.select(rules)
    control = AutomaticSelectionService(
        _Tracks(tracks.values),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(37),
    ).select(TrackSelectionService())

    assert [step.track_id for step in first.steps] == [step.track_id for step in second.steps]
    assert first.steps[0].track_id == real.id == control.id
    assert len({step.track_id for step in first.steps}) == 3
    assert tracks.calls == 3  # two snapshots plus the one real selection
    assert history.snapshot_calls == 3


def test_preview_never_repeats_a_track_to_fill_requested_depth() -> None:
    selector = AutomaticSelectionService(
        _Tracks((_track(1),)),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(7),
    )

    preview = selector.preview(TrackSelectionService(), 5)

    assert [step.track_id for step in preview.steps] == [1]
    assert preview.achieved_depth == 1
    assert preview.completion_reason is SelectionPreviewCompletion.NO_SAFE_CANDIDATE


def test_preview_counts_only_unavailable_candidates_in_selected_supply() -> None:
    selector = AutomaticSelectionService(
        _Tracks((_track(1), _track(2), _track(3))),
        _History({}, []),
        recent_track_limit=0,
    )
    preview = selector.preview(TrackSelectionService(), 5, excluded_track_ids=frozenset({1, 2, 99}))
    assert [step.track_id for step in preview.steps] == [3]
    assert preview.unavailable_candidate_count == 2
    assert preview.completion_reason is SelectionPreviewCompletion.NO_SAFE_CANDIDATE


def test_complete_preview_loads_one_catalog_snapshot_and_preserves_sequence(
    temporary_database,
) -> None:
    class CountingRepository(TrackRepository):
        snapshot_calls = 0

        def automatic_selection_snapshot(self):
            self.snapshot_calls += 1
            return super().automatic_selection_snapshot()

    class LegacyTrackSource:
        def __init__(self, repository: TrackRepository) -> None:
            self.repository = repository

        def automatic_candidates(self) -> list[Track]:
            return self.repository.automatic_candidates()

    with temporary_database.connect() as connection:
        connection.executemany(
            "INSERT INTO tracks(id,file_path,title,artist) VALUES (?,?,?,?)",
            [
                (1, "one.mp3", "One", "A"),
                (2, "two.mp3", "Two", "B"),
                (3, "three.mp3", "Three", "C"),
            ],
        )
    repository = CountingRepository(temporary_database)
    active = AutomaticSelectionService(
        repository,
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(41),
    )
    legacy = AutomaticSelectionService(
        LegacyTrackSource(repository),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(41),
    )

    active_preview = active.preview(TrackSelectionService(), 3)
    legacy_preview = legacy.preview(TrackSelectionService(), 3)

    assert repository.snapshot_calls == 1
    assert [step.track_id for step in active_preview.steps] == [
        step.track_id for step in legacy_preview.steps
    ]
    assert [step.rationale.tie_break_method for step in active_preview.steps] == [
        step.rationale.tie_break_method for step in legacy_preview.steps
    ]
    assert [
        step.rationale.evaluated_candidates[0].total_score for step in active_preview.steps
    ] == [step.rationale.evaluated_candidates[0].total_score for step in legacy_preview.steps]


def test_preview_simulates_track_artist_and_play_count_without_mutating_rules() -> None:
    tracks = _Tracks((_track(1, "A"), _track(2, "A"), _track(3, "B")))
    history = _History({}, [])
    repetition = RepetitionService(track_window_size=1, artist_window_size=1)
    rules = TrackSelectionService((repetition,))
    selector = AutomaticSelectionService(
        tracks, history, recent_track_limit=0, randomizer=random.Random(5)
    )

    preview = selector.preview(rules, 2)

    assert preview.achieved_depth == 2
    assert preview.steps[0].artist != preview.steps[1].artist
    assert preview.steps[0].track_id != preview.steps[1].track_id
    assert history.counts == {}
    assert not repetition._recent_track_ids
    assert not repetition._recent_artists


def test_preview_advances_only_its_immutable_sequence_context() -> None:
    observed = []

    class ObserveContextRule:
        def evaluate_rule(self, rule_input, context):
            observed.append(context.sequence)
            from party_player.selection_decision import hard_rule_evaluation

            return hard_rule_evaluation(
                rule_id="test.observe_preview_context",
                rule_version=1,
                context=context,
                reason_code="OBSERVED",
                reason="",
            )

    history = _History({}, [3])
    selector = AutomaticSelectionService(
        _Tracks((_track(1, "A"), _track(2, "B"), _track(3, "C"))),
        history,
        recent_track_limit=0,
        randomizer=random.Random(5),
    )

    preview = selector.preview(TrackSelectionService((ObserveContextRule(),)), 3)

    by_step = {
        step: next(
            context for context in observed if context is not None and context.step_index == step
        )
        for step in (1, 2, 3)
    }
    assert by_step[1].previous_track_id == 3
    assert by_step[2].previous_track_id == preview.steps[0].track_id
    assert by_step[3].previous_track_id == preview.steps[1].track_id
    assert all(context.previous_metadata is not None for context in by_step.values())
    assert history.counts == {}
    assert history.recent == [3]
    assert selector.last_rationale is None


def test_preview_continuity_uses_previous_preview_track_and_one_snapshot(
    temporary_database,
) -> None:
    class CountingRepository(TrackRepository):
        snapshot_calls = 0

        def automatic_selection_snapshot(self, previous_track_id=None):
            self.snapshot_calls += 1
            return super().automatic_selection_snapshot(previous_track_id)

    with temporary_database.connect() as connection:
        connection.executemany(
            """INSERT INTO tracks(id,file_path,title,artist,bpm,energy)
               VALUES (?,?,?,?,?,?)""",
            [
                (1, "one.mp3", "One", "A", 100, 50),
                (2, "two.mp3", "Two", "B", 110, 60),
                (3, "three.mp3", "Three", "C", 100, 50),
            ],
        )
        connection.executemany(
            """INSERT INTO track_metadata_field_state
               (track_id,field_key,source_type,confidence,review_status)
               VALUES (?,?,'MANUAL_CONFIRMATION',NULL,'CONFIRMED_WITH_VALUE')""",
            [(track_id, field) for track_id in (1, 2, 3) for field in ("bpm", "energy")],
        )
    repository = CountingRepository(temporary_database)
    history = _History({3: 1}, [3])
    selector = AutomaticSelectionService(
        repository,
        history,
        recent_track_limit=0,
        randomizer=random.Random(2),
        continuity_settings=SelectionContinuitySettings(
            ContinuityRuleSetting(True, 1.0),
            ContinuityRuleSetting(True, 1.0),
        ),
    )

    preview = selector.preview(TrackSelectionService(), 2)

    assert [step.track_id for step in preview.steps] == [1, 2]
    assert repository.snapshot_calls == 1
    second_rules = {
        rule.rule_id: rule
        for rule in preview.steps[1].rationale.rule_evaluations
        if rule.rule_id in {BPM_CONTINUITY_RULE_ID, ENERGY_CONTINUITY_RULE_ID}
    }
    assert dict(second_rules[BPM_CONTINUITY_RULE_ID].facts)["previous_value"] == 100.0
    assert dict(second_rules[ENERGY_CONTINUITY_RULE_ID].facts)["previous_value"] == 50.0
    assert history.counts == {3: 1}
    assert history.recent == [3]
    assert selector.last_rationale is None


def test_preview_genre_and_mood_use_previous_preview_track_and_one_snapshot() -> None:
    def metadata(
        track_id: int,
        main_genre: str,
        additional_genre: str,
        mood: str,
    ):
        return replace(
            missing_metadata_snapshot(track_id),
            main_genre=selection_metadata_value(
                main_genre,
                source=MetadataSource.MANUAL_CONFIRMATION,
                confidence=None,
                review_status=MetadataReviewStatus.CONFIRMED_WITH_VALUE,
            ),
            additional_genres=selection_metadata_terms(
                (additional_genre,),
                source=MetadataSource.MANUAL_CONFIRMATION,
                confidence=None,
                review_status=MetadataReviewStatus.CONFIRMED_WITH_VALUE,
            ),
            moods=selection_metadata_terms(
                (mood,),
                source=MetadataSource.MANUAL_CONFIRMATION,
                confidence=None,
                review_status=MetadataReviewStatus.CONFIRMED_WITH_VALUE,
            ),
        )

    @dataclass
    class SnapshotTracks:
        calls: int = 0

        def automatic_selection_snapshot(self, previous_track_id=None):
            self.calls += 1
            return (
                (_track(1, "A"), _track(2, "B"), _track(3, "C")),
                SelectionMetadataCatalogSnapshot(
                    (
                        metadata(1, "Rock", "rock", "ruhig"),
                        metadata(2, "House", "dance", "energetisch"),
                        metadata(3, "Jazz", "jazz", "ruhig"),
                    )
                ),
            )

    tracks = SnapshotTracks()
    history = _History({3: 1}, [3])
    selector = AutomaticSelectionService(
        tracks,
        history,
        recent_track_limit=0,
        randomizer=random.Random(2),
        continuity_settings=SelectionContinuitySettings(
            genre=ContinuityRuleSetting(True, 1.0),
            mood=ContinuityRuleSetting(True, 1.0),
        ),
    )

    preview = selector.preview(TrackSelectionService(), 2)

    assert [step.track_id for step in preview.steps] == [1, 2]
    assert tracks.calls == 1
    second_rules = {
        rule.rule_id: rule
        for rule in preview.steps[1].rationale.rule_evaluations
        if rule.rule_id in {GENRE_DIVERSITY_RULE_ID, MOOD_CONTINUITY_RULE_ID}
    }
    genre_facts = dict(second_rules[GENRE_DIVERSITY_RULE_ID].facts)
    assert genre_facts["previous_main_genre"] == "rock"
    assert genre_facts["candidate_main_genre"] == "house"
    assert second_rules[MOOD_CONTINUITY_RULE_ID].reason_code == "NO_MOOD_OVERLAP"
    assert history.counts == {3: 1}
    assert history.recent == [3]
    assert selector.last_rationale is None


def test_preview_keeps_productive_last_state_and_builds_consistent_rationales() -> None:
    selector = AutomaticSelectionService(
        _Tracks((_track(1, "A"), _track(2, "B"))),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(9),
    )
    selector.last_relaxation_stage = "SENTINEL"
    selector.last_rationale = None

    preview = selector.preview(TrackSelectionService(), 2)

    assert selector.last_relaxation_stage == "SENTINEL"
    assert selector.last_rationale is None
    assert preview.schema_version == 2
    assert preview.requested_depth == preview.achieved_depth == 2
    for position, step in enumerate(preview.steps, 1):
        assert step.position == position
        assert step.rationale.outcome is SelectionOutcome.ACCEPTED
        assert step.rationale.context_id == step.rationale.source_resolution.context.context_id
        assert step.rationale.selected_candidate.track_id == step.track_id
        assert (
            sum(
                item.decision_category is CandidateDecisionCategory.SELECTED
                for item in step.rationale.evaluated_candidates
            )
            == 1
        )
        assert "ignored-" not in repr(step.rationale)


def test_preview_stops_without_a_safe_candidate() -> None:
    class RejectAll:
        def evaluate(self, _entry, _track):
            return SelectionDecision.reject("BLOCKED_TRACK")

    selector = AutomaticSelectionService(
        _Tracks((_track(1),)), _History({}, []), recent_track_limit=0
    )

    preview = selector.preview(TrackSelectionService((RejectAll(),)), 3)

    assert preview.steps == ()
    assert preview.achieved_depth == 0
    assert preview.completion_reason is SelectionPreviewCompletion.NO_SAFE_CANDIDATE


def test_real_selection_and_complete_preview_each_use_three_data_queries(
    temporary_database,
) -> None:
    with temporary_database.connect() as connection:
        connection.executemany(
            "INSERT INTO tracks(id,file_path,title,artist) VALUES (?,?,?,?)",
            [(1, "one.mp3", "One", "A"), (2, "two.mp3", "Two", "B")],
        )
    statements: list[str] = []
    original_connect = temporary_database.connect

    @contextmanager
    def traced_connect() -> Iterator[sqlite3.Connection]:
        with original_connect() as connection:
            connection.set_trace_callback(statements.append)
            yield connection

    temporary_database.connect = traced_connect  # type: ignore[method-assign]
    selector = AutomaticSelectionService(
        TrackRepository(temporary_database),
        AutomaticSelectionHistory(temporary_database),
        recent_track_limit=0,
        randomizer=random.Random(4),
        continuity_settings=SelectionContinuitySettings(
            bpm=ContinuityRuleSetting(True, 1.0),
            energy=ContinuityRuleSetting(True, 1.0),
            genre=ContinuityRuleSetting(True, 1.0),
            mood=ContinuityRuleSetting(True, 1.0),
        ),
    )

    assert selector.select(TrackSelectionService()) is not None
    real_queries = [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith(("SELECT", "WITH"))
    ]
    statements.clear()
    preview = selector.preview(TrackSelectionService(), 2)
    preview_queries = [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith(("SELECT", "WITH"))
    ]

    assert preview.achieved_depth == 2
    assert len(real_queries) == 3
    assert len(preview_queries) == 3


def test_preview_summarizes_all_unapproved_candidates_once_and_approval_unlocks() -> None:
    class SuitabilityRepository:
        status = TrackSuitabilityStatus.UNKNOWN

        def get(self, track_id: int) -> TrackSuitability:
            return TrackSuitability(track_id, self.status)

    repository = SuitabilityRepository()
    tracks = tuple(_track(track_id, f"Artist {track_id}") for track_id in range(1, 77))
    selector = AutomaticSelectionService(
        _Tracks(tracks), _History({}, []), recent_track_limit=0, randomizer=random.Random(11)
    )
    rules = TrackSelectionService((TrackSuitabilityService(repository),))

    rejected = selector.preview(rules, 5)

    assert rejected.completion_reason is SelectionPreviewCompletion.NO_SAFE_CANDIDATE
    assert rejected.completion_rationale is not None
    assert rejected.completion_rationale.excluded_candidate_count == 76
    assert len(rejected.completion_rationale.evaluated_candidates) == 50
    assert [
        (item.reason_code, item.count) for item in rejected.completion_rationale.exclusion_summary
    ] == [("SUITABILITY_APPROVAL_REQUIRED", 76)]
    assert "ignored-" not in repr(rejected.completion_rationale)

    repository.status = TrackSuitabilityStatus.SUITABLE
    approved = selector.preview(rules, 1)

    assert approved.achieved_depth == 1


def test_preview_exception_cannot_advance_productive_rng_or_last_state() -> None:
    class BrokenRule:
        def evaluate(self, _entry, _track):
            raise RuntimeError("preview failure")

    tracks = _Tracks((_track(1), _track(2)))
    history = _History({}, [])
    selector = AutomaticSelectionService(
        tracks, history, recent_track_limit=0, randomizer=random.Random(21)
    )
    control = AutomaticSelectionService(
        _Tracks(tracks.values),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(21),
    )
    selector.last_relaxation_stage = "UNCHANGED"

    with pytest.raises(RuntimeError, match="preview failure"):
        selector.preview(TrackSelectionService((BrokenRule(),)), 2)

    assert selector.last_relaxation_stage == "UNCHANGED"
    assert selector.last_rationale is None
    assert selector.select(TrackSelectionService()).id == control.select(TrackSelectionService()).id
    assert history.counts == {}


def test_preview_never_performs_file_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_file_access(*_args, **_kwargs):
        raise AssertionError("Vorschau darf keine Dateioperation auslösen")

    monkeypatch.setattr("pathlib.Path.exists", fail_file_access)
    selector = AutomaticSelectionService(
        _Tracks((_track(1),)), _History({}, []), recent_track_limit=0
    )

    preview = selector.preview(TrackSelectionService(), 1)

    assert preview.achieved_depth == 1


def test_preview_advances_copied_persistent_repetition_history() -> None:
    class EmptyHistoryRepository:
        def recent_completed(self, _limit):
            return []

        def completed_since(self, _since):
            return []

    repetition = PersistentRepetitionService(
        EmptyHistoryRepository(),
        track_window_size=1,
        track_window_minutes=0,
        artist_window_size=1,
        artist_window_minutes=0,
    )
    selector = AutomaticSelectionService(
        _Tracks((_track(1, "A"), _track(2, "A"), _track(3, "B"))),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(5),
    )

    preview = selector.preview(TrackSelectionService((repetition,)), 2)

    assert preview.achieved_depth == 2
    assert preview.steps[0].artist != preview.steps[1].artist
    assert repetition._preview_plays == []


def test_preview_advances_time_for_persistent_repetition_windows() -> None:
    class EmptyHistoryRepository:
        def recent_completed(self, _limit):
            return []

        def completed_since(self, _since):
            return []

    started_at = datetime(2026, 9, 6, 18, 0)
    repetition = PersistentRepetitionService(
        EmptyHistoryRepository(),
        track_window_size=0,
        track_window_minutes=2,
        artist_window_size=0,
        artist_window_minutes=2,
        clock=lambda: started_at,
    )
    selector = AutomaticSelectionService(
        _Tracks((_track(1, "A"), _track(2, "A"), _track(3, "B"))),
        _History({}, []),
        recent_track_limit=0,
        randomizer=random.Random(5),
    )

    preview = selector.preview(TrackSelectionService((repetition,)), 3)

    assert preview.achieved_depth == 3
    assert len({step.track_id for step in preview.steps}) == 3
    assert sorted(step.artist for step in preview.steps) == ["A", "A", "B"]


def test_rng_snapshot_is_serialized_with_real_selection() -> None:
    class BlockingHistory(_History):
        def __init__(self) -> None:
            super().__init__({}, [])
            self.snapshot_started = Event()
            self.release_snapshot = Event()

        def preview_snapshot(self) -> _HistorySnapshot:
            self.snapshot_started.set()
            assert self.release_snapshot.wait(timeout=2)
            return super().preview_snapshot()

    tracks = _Tracks((_track(1, "A"), _track(2, "B"), _track(3, "C")))
    history = BlockingHistory()
    selector = AutomaticSelectionService(
        tracks, history, recent_track_limit=0, randomizer=random.Random(31)
    )
    preview_result = []
    real_result = []
    preview_thread = Thread(
        target=lambda: preview_result.append(selector.preview(TrackSelectionService(), 1))
    )
    real_thread = Thread(
        target=lambda: real_result.append(selector.select(TrackSelectionService()))
    )

    preview_thread.start()
    assert history.snapshot_started.wait(timeout=2)
    real_thread.start()
    assert real_result == []
    history.release_snapshot.set()
    preview_thread.join(timeout=2)
    real_thread.join(timeout=2)

    assert not preview_thread.is_alive() and not real_thread.is_alive()
    assert preview_result[0].steps[0].track_id == real_result[0].id


@pytest.mark.parametrize("depth", [0, -1, 11])
def test_preview_rejects_invalid_depth(depth: int) -> None:
    selector = AutomaticSelectionService(_Tracks((_track(1),)), _History({}, []))

    with pytest.raises(ValueError, match="zwischen 1 und 10"):
        selector.preview(TrackSelectionService(), depth)
