"""History-aware deterministic automatic selection tests."""

from datetime import datetime, timedelta
from pathlib import Path
import random
import logging
from threading import Event, Thread
from types import SimpleNamespace

import party_player.automatic_selection as automatic_selection_module
import pytest
from party_player.automatic_selection import (
    AutomaticRecentTrackRule,
    AutomaticSelectionHistory,
    AutomaticSelectionService,
)
from party_player.database.connection import Database
from party_player.database.migrations import migrate
from party_player.enums import CompletionStatus, EmptyQueuePolicy, QueueSource, QueueStatus
from party_player.queue_service import QueueService
from party_player.repositories.track_repository import TrackRepository
from party_player.repository import PartyPlayerRepository
from party_player.models import QueueEntry, SavedQueueEntry, Track
from party_player.repositories.saved_queue_repository import SavedQueueRepository
from party_player.track_selection import TrackSelectionService
from party_player.track_selection import SelectionDecision
from party_player.track_suitability import (
    TrackSuitabilityRepository,
    TrackSuitabilityService,
)
from party_player.selection_decision import (
    CandidateDecisionCategory,
    RuleOutcome,
    SelectionOutcome,
)
from party_player.selection_decision import SelectionContext, SelectionRuleInput
from party_player.emergency_playlist import EmergencyMediaType, LocalEmergencyPlaylistService
from party_player.emergency_storage import EmergencyDriveKind, EmergencyStoragePolicy
from party_player.file_availability import FileAvailabilityService
from party_player.selection_source import SelectionSourceClass, SourceResolutionReason
from party_player.selection_continuity import (
    BPM_CONTINUITY_RULE_ID,
    ENERGY_CONTINUITY_RULE_ID,
    GENRE_DIVERSITY_RULE_ID,
    MOOD_CONTINUITY_RULE_ID,
    ContinuityRuleSetting,
    SelectionContinuitySettings,
)
from party_player.selection_rule_settings import (
    PLAY_COUNT_RULE_ID,
    RATING_RULE_ID,
    SelectionScoringSettings,
    SoftRuleSetting,
)


def _database(path: Path) -> tuple[Database, int]:
    database = Database(path)
    migrate(database)
    with database.connect() as connection:
        connection.executemany(
            """INSERT INTO tracks (id, file_path, title, artist)
               VALUES (?, ?, ?, ?)""",
            [
                (1, str(path.parent / "one.mp3"), "One", "A"),
                (2, str(path.parent / "two.mp3"), "Two", "B"),
                (3, str(path.parent / "three.mp3"), "Three", "C"),
            ],
        )
    repository = PartyPlayerRepository(database)
    session = repository.create_session("Automatic")
    return database, session.session_id


def _played(
    repository: PartyPlayerRepository,
    session_id: int,
    track_id: int,
    completed_at: datetime,
) -> None:
    repository.add_history(
        session_id,
        track_id,
        "A",
        completed_at - timedelta(minutes=3),
        CompletionStatus.COMPLETED,
        180,
        completed_at=completed_at,
    )


def test_selection_avoids_recent_and_prefers_lower_play_count(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "automatic.db")
    repository = PartyPlayerRepository(database)
    now = datetime(2026, 7, 27, 12, 0)
    _played(repository, session_id, 1, now - timedelta(minutes=3))
    _played(repository, session_id, 1, now - timedelta(minutes=2))
    _played(repository, session_id, 2, now - timedelta(minutes=1))
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=1,
        randomizer=random.Random(4),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None
    assert selected.id == 3
    assert selector.last_rationale is not None
    assert selector.last_rationale.outcome is SelectionOutcome.ACCEPTED
    assert selector.last_rationale.selected_candidate is not None
    assert selector.last_rationale.selected_candidate.track_id == selected.id
    assert (
        selector.last_rationale.tie_break_method
        == "PRIMARY_PLAY_COUNT_THEN_SECONDARY_SCORE_THEN_STABLE_ID_THEN_INJECTED_RNG"
    )


def test_rating_orders_candidates_only_when_play_counts_are_equal(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "rating-score.db")
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET rating = 1 WHERE id = 1")
        connection.execute("UPDATE tracks SET rating = 5 WHERE id = 2")
        connection.execute("UPDATE tracks SET rating = NULL WHERE id = 3")
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(4),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 2
    assert selector.last_rationale is not None
    selected_evaluation = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.candidate.track_id == selected.id
    )
    assert selected_evaluation.total_score == 2
    assert [rule.rule_id for rule in selected_evaluation.rules[-2:]] == [
        "selection.play_count",
        "selection.rating",
    ]
    assert selected_evaluation.decision_category is CandidateDecisionCategory.SELECTED
    assert selected_evaluation.decision_reason_code == "SELECTED_HIGHEST_SECONDARY_SCORE"
    lower = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.accepted and item.candidate.track_id == 1
    )
    assert lower.decision_category is CandidateDecisionCategory.ELIGIBLE_NOT_SELECTED
    assert lower.decision_reason_code == "LOWER_SECONDARY_SCORE"


def test_one_fewer_play_always_outweighs_rating_difference(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "play-count-dominates.db")
    repository = PartyPlayerRepository(database)
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET rating = 1 WHERE id = 1")
        connection.execute("UPDATE tracks SET rating = 5 WHERE id = 2")
        connection.execute("UPDATE tracks SET rating = 5 WHERE id = 3")
    _played(repository, session_id, 2, datetime(2026, 7, 27, 12, 0))
    _played(repository, session_id, 3, datetime(2026, 7, 27, 12, 1))
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(4),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 1
    assert selector.last_rationale is not None
    assert selector.last_rationale.primary_play_count == 0
    assert selector.last_rationale.primary_candidate_count == 1
    higher_counts = [
        item for item in selector.last_rationale.evaluated_candidates if item.play_count == 1
    ]
    assert higher_counts
    assert all(not item.in_primary_play_group for item in higher_counts)
    assert all(item.decision_reason_code == "HIGHER_PLAY_COUNT" for item in higher_counts)


def test_continuity_scores_only_primary_play_group_and_cannot_overrule_it(
    tmp_path: Path,
) -> None:
    database, session_id = _database(tmp_path / "continuity-primary.db")
    repository = PartyPlayerRepository(database)
    _played(repository, session_id, 3, datetime(2026, 7, 27, 11, 59))
    _played(repository, session_id, 2, datetime(2026, 7, 27, 12, 0))
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET bpm=70, energy=0 WHERE id=1")
        connection.execute("UPDATE tracks SET bpm=100, energy=50 WHERE id=2")
        connection.execute("UPDATE tracks SET bpm=100, energy=50 WHERE id=3")
        connection.executemany(
            """INSERT INTO track_metadata_field_state
               (track_id,field_key,source_type,confidence,review_status)
               VALUES (?,?,'MANUAL_CONFIRMATION',NULL,'CONFIRMED_WITH_VALUE')""",
            [(track_id, field) for track_id in (1, 2, 3) for field in ("bpm", "energy")],
        )
    settings = SelectionContinuitySettings(
        ContinuityRuleSetting(True, 2.0),
        ContinuityRuleSetting(True, 2.0),
    )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(4),
        continuity_settings=settings,
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 1
    assert selector.last_rationale is not None
    selected_evaluation = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.candidate.track_id == 1
    )
    assert selected_evaluation.secondary_score == -4.0
    assert [
        rule.rule_id
        for rule in selected_evaluation.rules
        if rule.rule_id in {BPM_CONTINUITY_RULE_ID, ENERGY_CONTINUITY_RULE_ID}
    ] == [BPM_CONTINUITY_RULE_ID, ENERGY_CONTINUITY_RULE_ID]
    higher_play_groups = [
        item for item in selector.last_rationale.evaluated_candidates if item.play_count == 1
    ]
    assert higher_play_groups
    assert all(
        not any(
            rule.rule_id in {BPM_CONTINUITY_RULE_ID, ENERGY_CONTINUITY_RULE_ID}
            for rule in item.rules
        )
        for item in higher_play_groups
    )


def test_bpm_and_energy_contributions_add_to_secondary_score(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "continuity-secondary.db")
    _played(
        PartyPlayerRepository(database),
        session_id,
        3,
        datetime(2026, 7, 27, 12, 0),
    )
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET bpm=105, energy=60 WHERE id=1")
        connection.execute("UPDATE tracks SET bpm=130, energy=100 WHERE id=2")
        connection.execute("UPDATE tracks SET bpm=100, energy=50 WHERE id=3")
        connection.executemany(
            """INSERT INTO track_metadata_field_state
               (track_id,field_key,source_type,confidence,review_status)
               VALUES (?,?,'MANUAL_CONFIRMATION',NULL,'CONFIRMED_WITH_VALUE')""",
            [(track_id, field) for track_id in (1, 2, 3) for field in ("bpm", "energy")],
        )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(9),
        continuity_settings=SelectionContinuitySettings(
            ContinuityRuleSetting(True, 1.0),
            ContinuityRuleSetting(True, 1.0),
        ),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 1
    assert selector.last_rationale is not None
    assert selector.last_rationale.secondary_score == 2.0
    selected_evaluation = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.candidate.track_id == 1
    )
    contributions = [
        rule.score_delta
        for rule in selected_evaluation.rules
        if rule.rule_id in {BPM_CONTINUITY_RULE_ID, ENERGY_CONTINUITY_RULE_ID}
    ]
    assert contributions == [1.0, 1.0]

    class RejectBestContinuity:
        def evaluate(self, _entry, track):
            if track.id == 1:
                return SelectionDecision.reject("BLOCKED_TRACK")
            return SelectionDecision.allow()

    hard_rule_selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(9),
        continuity_settings=SelectionContinuitySettings(
            ContinuityRuleSetting(True, 1.0),
            ContinuityRuleSetting(True, 1.0),
        ),
    )

    hard_rule_selected = hard_rule_selector.select(TrackSelectionService((RejectBestContinuity(),)))

    assert hard_rule_selected is not None and hard_rule_selected.id == 2


def test_all_metadata_and_rating_contributions_add_without_overriding_hard_rules(
    tmp_path: Path,
) -> None:
    database, session_id = _database(tmp_path / "all-continuity-secondary.db")
    _played(PartyPlayerRepository(database), session_id, 3, datetime(2026, 7, 27, 12, 0))
    with database.connect() as connection:
        connection.execute(
            "UPDATE tracks SET genre='Rock', bpm=105, energy=60, rating=4 WHERE id=1"
        )
        connection.execute(
            "UPDATE tracks SET genre='House', bpm=130, energy=100, rating=3 WHERE id=2"
        )
        connection.execute(
            "UPDATE tracks SET genre='Jazz', bpm=100, energy=50, rating=3 WHERE id=3"
        )
        connection.executemany(
            """INSERT INTO track_metadata_field_state
               (track_id,field_key,source_type,confidence,review_status)
               VALUES (?,?,'MANUAL_CONFIRMATION',NULL,'CONFIRMED_WITH_VALUE')""",
            [
                (track_id, field)
                for track_id in (1, 2, 3)
                for field in ("main_genre", "additional_genres", "bpm", "energy", "moods")
            ],
        )
        connection.executemany(
            """INSERT INTO metadata_terms
               (id,term_type,normalized_key,display_name)
               VALUES (?,?,?,?)""",
            [
                (1, "ADDITIONAL_GENRE", "rock", "Rock"),
                (2, "ADDITIONAL_GENRE", "house", "House"),
                (3, "ADDITIONAL_GENRE", "jazz", "Jazz"),
                (4, "MOOD", "ruhig", "Ruhig"),
                (5, "MOOD", "energetisch", "Energetisch"),
            ],
        )
        connection.executemany(
            "INSERT INTO track_metadata_terms(track_id,term_id) VALUES (?,?)",
            [(1, 1), (1, 4), (2, 2), (2, 5), (3, 3), (3, 4)],
        )
    settings = SelectionContinuitySettings(
        bpm=ContinuityRuleSetting(True, 1.0),
        energy=ContinuityRuleSetting(True, 1.0),
        genre=ContinuityRuleSetting(True, 1.0),
        mood=ContinuityRuleSetting(True, 1.0),
    )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(9),
        continuity_settings=settings,
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 1
    assert selector.last_rationale is not None
    selected_evaluation = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.candidate.track_id == 1
    )
    assert selected_evaluation.secondary_score == 4.0
    contributions = {rule.rule_id: rule.score_delta for rule in selected_evaluation.rules}
    assert contributions[BPM_CONTINUITY_RULE_ID] == 1.0
    assert contributions[ENERGY_CONTINUITY_RULE_ID] == 1.0
    assert contributions[GENRE_DIVERSITY_RULE_ID] == 0.0
    assert contributions[MOOD_CONTINUITY_RULE_ID] == 1.0

    class RejectBestMetadata:
        def evaluate(self, _entry, track):
            return (
                SelectionDecision.reject("BLOCKED_TRACK")
                if track.id == 1
                else SelectionDecision.allow()
            )

    blocked_selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(9),
        continuity_settings=settings,
    )

    blocked = blocked_selector.select(TrackSelectionService((RejectBestMetadata(),)))

    assert blocked is not None and blocked.id == 2


def test_disabled_play_count_rule_leaves_selection_to_secondary_score(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "disabled-play-rank.db")
    repository = PartyPlayerRepository(database)
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET rating = 1 WHERE id = 1")
        connection.execute("UPDATE tracks SET rating = 5 WHERE id = 2")
    _played(repository, session_id, 2, datetime(2026, 7, 27, 12, 0))
    settings = SelectionScoringSettings(
        SoftRuleSetting(PLAY_COUNT_RULE_ID, False, 10.0),
        SoftRuleSetting(RATING_RULE_ID, True, 1.0),
    )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(3),
        rule_settings=SimpleNamespace(load=lambda: settings),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None and selected.id == 2
    assert selector.last_rationale is not None
    assert selector.last_rationale.primary_play_count is None
    assert selector.last_rationale.primary_candidate_count == 3


def test_real_selection_context_uses_last_completed_history_track(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "sequence-context.db")
    repository = PartyPlayerRepository(database)
    _played(repository, session_id, 1, datetime(2026, 7, 27, 12, 0))
    _played(repository, session_id, 2, datetime(2026, 7, 27, 12, 1))
    observed = []

    class ObserveContextRule:
        def evaluate_rule(self, rule_input, context):
            observed.append(context.sequence)
            return automatic_selection_module.hard_rule_evaluation(
                rule_id="test.observe_context",
                rule_version=1,
                context=context,
                reason_code="OBSERVED",
                reason="",
            )

    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(7),
    )

    assert selector.select(TrackSelectionService((ObserveContextRule(),))) is not None
    assert observed
    assert all(context is not None for context in observed)
    assert all(context.previous_track_id == 2 for context in observed if context is not None)
    assert all(context.step_index == 0 for context in observed if context is not None)
    assert all(
        context.previous_metadata is not None and context.previous_metadata.track_id == 2
        for context in observed
        if context is not None
    )


def test_real_selection_context_is_empty_without_completed_history(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "empty-sequence-context.db")
    observed = []

    class ObserveContextRule:
        def evaluate_rule(self, rule_input, context):
            observed.append(context.sequence)
            return automatic_selection_module.hard_rule_evaluation(
                rule_id="test.observe_empty_context",
                rule_version=1,
                context=context,
                reason_code="OBSERVED",
                reason="",
            )

    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=random.Random(8),
    )

    assert selector.select(TrackSelectionService((ObserveContextRule(),))) is not None
    assert observed
    assert all(context.previous_track_id is None for context in observed if context is not None)
    assert all(context.previous_metadata is None for context in observed if context is not None)


def test_metadata_snapshot_is_behavior_neutral_and_does_not_change_rng_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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

    class CountingRandom(random.Random):
        def __init__(self, seed: int) -> None:
            super().__init__(seed)
            self.choice_calls = 0

        def choice(self, sequence):
            self.choice_calls += 1
            return super().choice(sequence)

    database, _session_id = _database(tmp_path / "snapshot-neutral.db")
    monkeypatch.setattr(
        automatic_selection_module.uuid, "uuid4", lambda: SimpleNamespace(hex="same-context")
    )
    repository = CountingRepository(database)
    active_random = CountingRandom(31)
    legacy_random = CountingRandom(31)
    active = AutomaticSelectionService(
        repository,
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=active_random,
    )
    legacy = AutomaticSelectionService(
        LegacyTrackSource(repository),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=legacy_random,
    )

    active_track = active.select(TrackSelectionService())
    legacy_track = legacy.select(TrackSelectionService())

    assert active_track is not None and legacy_track is not None
    assert active_track.id == legacy_track.id
    assert repository.snapshot_calls == 1
    assert active_random.choice_calls == legacy_random.choice_calls
    assert active.last_rationale == legacy.last_rationale
    assert active.last_rationale is not None
    assert all(
        rule.rule_id
        not in {
            BPM_CONTINUITY_RULE_ID,
            ENERGY_CONTINUITY_RULE_ID,
            GENRE_DIVERSITY_RULE_ID,
            MOOD_CONTINUITY_RULE_ID,
        }
        for rule in active.last_rationale.rule_evaluations
    )


def test_same_seed_and_input_produce_same_scored_selection(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "scored-seed.db")
    first = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(19),
    )
    second = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(19),
    )

    first_selected = first.select(TrackSelectionService())
    second_selected = second.select(TrackSelectionService())

    assert first_selected is not None and second_selected is not None
    assert first_selected.id == second_selected.id


def test_candidate_container_order_cannot_change_seeded_tie_result(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "stable-candidate-order.db")
    tracks = TrackRepository(database).automatic_candidates()
    history = AutomaticSelectionHistory(database)
    ascending = SimpleNamespace(automatic_candidates=lambda: list(tracks))
    descending = SimpleNamespace(automatic_candidates=lambda: list(reversed(tracks)))
    first = AutomaticSelectionService(ascending, history, randomizer=random.Random(23))
    second = AutomaticSelectionService(descending, history, randomizer=random.Random(23))

    first_selected = first.select(TrackSelectionService())
    second_selected = second.select(TrackSelectionService())

    assert first_selected is not None and second_selected is not None
    assert first_selected.id == second_selected.id


def test_rng_runs_once_only_for_a_complete_score_tie(tmp_path: Path) -> None:
    class CountingRandom(random.Random):
        def __init__(self) -> None:
            super().__init__(17)
            self.choice_calls = 0

        def choice(self, sequence):
            self.choice_calls += 1
            return super().choice(sequence)

    database, _session_id = _database(tmp_path / "rng-only-for-tie.db")
    tracks = TrackRepository(database)
    history = AutomaticSelectionHistory(database)
    tied_random = CountingRandom()
    tied = AutomaticSelectionService(tracks, history, randomizer=tied_random)

    assert tied.select(TrackSelectionService()) is not None
    assert tied_random.choice_calls == 1
    assert tied.last_rationale is not None
    categories = [item.decision_category for item in tied.last_rationale.evaluated_candidates]
    assert categories.count(CandidateDecisionCategory.SELECTED) == 1
    assert categories.count(CandidateDecisionCategory.ELIGIBLE_NOT_SELECTED) == 2
    assert tied.last_rationale.decision_reason_code == "SELECTED_RNG_TIE_BREAK"

    with database.connect() as connection:
        connection.execute("UPDATE tracks SET rating = 5 WHERE id = 1")
        connection.execute("UPDATE tracks SET rating = 1 WHERE id IN (2, 3)")
    unique_random = CountingRandom()
    unique = AutomaticSelectionService(tracks, history, randomizer=unique_random)

    selected = unique.select(TrackSelectionService())

    assert selected is not None and selected.id == 1
    assert unique_random.choice_calls == 0


def test_rng_receives_only_finalists_from_the_primary_play_group(tmp_path: Path) -> None:
    class RecordingRandom(random.Random):
        finalist_ids: tuple[int, ...] = ()

        def choice(self, sequence):
            self.finalist_ids = tuple(item[0].id for item in sequence)
            return sequence[0]

    database, session_id = _database(tmp_path / "primary-finalists.db")
    _played(
        PartyPlayerRepository(database),
        session_id,
        3,
        datetime(2026, 7, 27, 12, 0),
    )
    randomizer = RecordingRandom()
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=0,
        randomizer=randomizer,
    )

    assert selector.select(TrackSelectionService()) is not None
    assert randomizer.finalist_ids == (1, 2)
    assert selector.last_rationale is not None
    assert selector.last_rationale.final_tie_candidate_count == 2


def test_reading_rationale_does_not_consume_rng_or_change_selection(tmp_path: Path) -> None:
    class CountingRandom(random.Random):
        def __init__(self) -> None:
            super().__init__(29)
            self.choice_calls = 0

        def choice(self, sequence):
            self.choice_calls += 1
            return super().choice(sequence)

    database, _session_id = _database(tmp_path / "rationale-read-rng.db")
    randomizer = CountingRandom()
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=randomizer,
    )

    selected = selector.select(TrackSelectionService())
    calls_after_selection = randomizer.choice_calls
    rationale = selector.last_rationale
    assert rationale is not None
    _ = (rationale.rule_evaluations, rationale.exclusion_reasons, repr(rationale))

    assert selected is not None
    assert randomizer.choice_calls == calls_after_selection == 1


def test_selection_rationale_explains_relaxation_without_changing_rng_result(
    tmp_path: Path,
) -> None:
    class ArtistDistanceRule:
        rule_id = "test.artist_distance"
        rule_version = 1

        def evaluate(self, _entry, _track):
            return SelectionDecision.reject("ARTIST_REPETITION", reason="too recent")

    database, _session_id = _database(tmp_path / "rationale-relaxation.db")
    expected = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(11),
    ).select(TrackSelectionService((ArtistDistanceRule(),)))
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(11),
    )

    selected = selector.select(TrackSelectionService((ArtistDistanceRule(),)))

    assert selected is not None and expected is not None
    assert selected.id == expected.id
    assert selector.last_rationale is not None
    assert selector.last_rationale.relaxation_stage == "ARTIST_DISTANCE"
    assert any(
        evaluation.result_code is RuleOutcome.RELAXED
        and evaluation.reason_code == "ARTIST_REPETITION"
        for evaluation in selector.last_rationale.rule_evaluations
    )


def test_recent_track_rule_is_relaxed_only_at_track_distance() -> None:
    entry = QueueEntry(
        -1,
        1,
        0,
        QueueStatus.WAITING,
        source=QueueSource.AUTOMATIC,
    )
    track = Track(1, "one.mp3", "One", "Artist", "", 120.0)
    rule_input = SelectionRuleInput.from_values(entry, track)
    rule = AutomaticRecentTrackRule({1})

    strict = rule.evaluate_rule(rule_input, SelectionContext("strict", "STRICT"))
    artist = rule.evaluate_rule(
        rule_input,
        SelectionContext(
            "artist",
            "ARTIST_DISTANCE",
            frozenset({"ARTIST_REPETITION"}),
        ),
    )
    track_distance = rule.evaluate_rule(
        rule_input,
        SelectionContext(
            "track",
            "TRACK_DISTANCE",
            frozenset({"ARTIST_REPETITION", "TRACK_REPETITION", "RECENT_TRACK"}),
        ),
    )

    assert strict.result_code is RuleOutcome.EXCLUDE
    assert artist.result_code is RuleOutcome.EXCLUDE
    assert track_distance.result_code is RuleOutcome.RELAXED


def test_selection_rationale_is_bounded_and_keeps_selected_candidate(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "bounded-rationale.db")
    with database.connect() as connection:
        connection.executemany(
            "INSERT INTO tracks (id, file_path, title, artist) VALUES (?, ?, ?, ?)",
            [
                (track_id, f"{track_id}.mp3", f"Track {track_id}", f"Artist {track_id}")
                for track_id in range(4, 65)
            ],
        )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(5),
    )

    selected = selector.select(TrackSelectionService())

    assert selected is not None
    assert selector.last_rationale is not None
    assert len(selector.last_rationale.evaluated_candidates) == 50
    assert selector.last_rationale.evaluated_candidate_count == 64
    assert selector.last_rationale.omitted_candidate_count == 14
    assert selector.last_rationale.selected_candidate is not None
    assert selector.last_rationale.selected_candidate.track_id == selected.id
    assert selector.last_rationale.warnings
    selected_summaries = [
        evaluation
        for evaluation in selector.last_rationale.evaluated_candidates
        if evaluation.accepted and evaluation.candidate.track_id == selected.id
    ]
    assert len(selected_summaries) == 1
    assert all(
        evaluation.relaxation_stage == selector.last_rationale.relaxation_stage
        for evaluation in selected_summaries[0].rules
    )


def test_bounded_rationale_keeps_rng_reason_when_tied_candidates_are_omitted(
    tmp_path: Path,
) -> None:
    class RejectFirstFifty:
        def evaluate(self, _entry, track):
            if track.id <= 50:
                return SelectionDecision.reject("BLOCKED_TRACK")
            return None

    class SelectLast(random.Random):
        def choice(self, sequence):
            return sequence[-1]

    database, _session_id = _database(tmp_path / "bounded-tie-rationale.db")
    with database.connect() as connection:
        connection.executemany(
            "INSERT INTO tracks (id, file_path, title, artist) VALUES (?, ?, ?, ?)",
            [
                (track_id, f"{track_id}.mp3", f"Track {track_id}", f"Artist {track_id}")
                for track_id in range(4, 65)
            ],
        )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=SelectLast(),
    )

    selected = selector.select(TrackSelectionService((RejectFirstFifty(),)))

    assert selected is not None and selected.id == 64
    assert selector.last_rationale is not None
    assert len(selector.last_rationale.evaluated_candidates) == 50
    assert selector.last_rationale.evaluated_candidate_count == 64
    assert selector.last_rationale.omitted_candidate_count == 14
    selected_summaries = [
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.decision_category is CandidateDecisionCategory.SELECTED
    ]
    assert len(selected_summaries) == 1
    assert selected_summaries[0].candidate.track_id == 64
    assert selected_summaries[0].decision_reason_code == "SELECTED_RNG_TIE_BREAK"
    assert selector.last_rationale.decision_reason_code == "SELECTED_RNG_TIE_BREAK"


def test_overlapping_selections_publish_the_last_completed_rationale(
    tmp_path: Path, monkeypatch
) -> None:
    class BlockingFirstRule:
        rule_id = "test.blocking"
        rule_version = 1

        def __init__(self) -> None:
            self.first_started = Event()
            self.release_first = Event()
            self.calls = 0

        def evaluate(self, _entry, _track):
            self.calls += 1
            if self.calls == 1:
                self.first_started.set()
                assert self.release_first.wait(timeout=5)
            return None

    database, _session_id = _database(tmp_path / "parallel-rationale.db")
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(2),
    )
    rule = BlockingFirstRule()
    contexts = iter([SimpleNamespace(hex="first-context"), SimpleNamespace(hex="second-context")])
    monkeypatch.setattr(automatic_selection_module.uuid, "uuid4", lambda: next(contexts))
    results = []

    first = Thread(target=lambda: results.append(selector.select(TrackSelectionService((rule,)))))
    second = Thread(target=lambda: results.append(selector.select(TrackSelectionService((rule,)))))
    first.start()
    assert rule.first_started.wait(timeout=5)
    second.start()
    rule.release_first.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert not first.is_alive() and not second.is_alive()
    assert len(results) == 2
    assert selector.last_rationale is not None
    assert selector.last_rationale.context_id == "second-context"


def test_failed_selection_clears_previous_rationale(tmp_path: Path, monkeypatch) -> None:
    database, _session_id = _database(tmp_path / "failed-rationale.db")
    history = AutomaticSelectionHistory(database)
    selector = AutomaticSelectionService(
        TrackRepository(database),
        history,
        randomizer=random.Random(2),
    )
    assert selector.select(TrackSelectionService()) is not None
    assert selector.last_rationale is not None

    def fail(_limit: int) -> set[int]:
        raise RuntimeError("history unavailable")

    monkeypatch.setattr(history, "preview_snapshot", lambda: fail(1))

    with pytest.raises(RuntimeError, match="history unavailable"):
        selector.select(TrackSelectionService())

    assert selector.last_rationale is None
    assert selector.last_relaxation_stage == "NONE"


def test_empty_queue_can_create_automatic_entry_with_injected_rng(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "queue-automatic.db")
    tracks = TrackRepository(database)
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        randomizer=random.Random(7),
    )
    service = QueueService(
        PartyPlayerRepository(database),
        tracks,
        session_id,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
        automatic_selection=selector,
    )

    candidate = service.get_next_candidate()

    assert candidate is not None
    assert candidate.source is QueueSource.AUTOMATIC
    assert candidate.priority == QueueSource.AUTOMATIC.default_priority
    assert service.last_source_resolution is not None
    assert service.last_source_resolution.selected_source is SelectionSourceClass.AUTOMATIC
    assert (
        service.last_source_resolution.reason
        is SourceResolutionReason.AUTOMATIC_REQUIRED_EMPTY_QUEUE
    )
    assert selector.last_rationale is not None
    assert service.last_selection_rationale is selector.last_rationale
    assert selector.last_rationale.source_resolution is service.last_source_resolution
    assert (
        service.last_source_resolution.context.selection_rationale_context_id
        == selector.last_rationale.context_id
        == service.last_source_resolution.context.context_id
    )
    assert len(service.entries()) == 1
    with database.connect() as connection:
        events = [
            str(row["event_code"])
            for row in connection.execute("SELECT event_code FROM session_audit_events ORDER BY id")
        ]
    assert events == ["RULE_RELAXATION", "AUTOMATIC_SELECTION", "QUEUE_ADDED"]

    _track, availability = service.revalidate_candidate(candidate.queue_id)

    assert not availability.accepted and availability.code == "FILE_MISSING"
    assert service.last_selection_rationale is not None
    selected_trace = next(
        item
        for item in service.last_selection_rationale.evaluated_candidates
        if item.candidate.track_id == candidate.track_id
        and item.decision_category is CandidateDecisionCategory.EXCLUDED
    )
    assert selected_trace.decision_reason_code == "FILE_MISSING"
    assert service.last_selection_rationale.selected_candidate is None


def test_existing_manual_queue_entry_prevents_automatic_scoring(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "manual-before-score.db")
    tracks = TrackRepository(database)
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        randomizer=random.Random(7),
    )
    service = QueueService(
        PartyPlayerRepository(database),
        tracks,
        session_id,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
        automatic_selection=selector,
    )
    manual = service.add(1, source=QueueSource.MANUAL)

    candidate = service.get_next_candidate()

    assert candidate == manual
    assert selector.last_rationale is None
    assert service.last_source_resolution is not None
    assert not service.last_source_resolution.automatic_required
    source_context_id = service.last_source_resolution.context.context_id

    _track, decision = service.revalidate_candidate(manual.queue_id)

    assert not decision.accepted and decision.code == "FILE_MISSING"
    assert service.last_selection_rationale is not None
    assert service.last_selection_rationale.context_id == source_context_id
    assert service.last_selection_rationale.source_resolution is service.last_source_resolution
    evaluated = service.last_selection_rationale.evaluated_candidates[0]
    assert evaluated.decision_category is CandidateDecisionCategory.EXCLUDED
    assert evaluated.decision_reason_code == "FILE_MISSING"


def test_cancelled_revalidation_replaces_selected_source_rationale(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "cancelled-rationale.db")
    tracks = TrackRepository(database)
    service = QueueService(PartyPlayerRepository(database), tracks, session_id)
    manual = service.add(1, source=QueueSource.MANUAL)
    assert service.get_next_candidate() == manual

    track, decision = service.revalidate_candidate(manual.queue_id, cancelled=lambda: True)

    assert track is None and decision.code == "CANDIDATE_CANCELLED"
    assert service.last_selection_rationale is not None
    assert service.last_selection_rationale.selected_candidate is None
    candidate = service.last_selection_rationale.evaluated_candidates[0]
    assert candidate.decision_category is CandidateDecisionCategory.EXCLUDED
    assert candidate.decision_reason_code == "CANDIDATE_CANCELLED"


@pytest.mark.parametrize("expected_stage", ["STRICT", "ARTIST_DISTANCE", "TRACK_DISTANCE"])
def test_selected_candidate_is_scored_in_every_relaxation_stage(
    tmp_path: Path,
    expected_stage: str,
) -> None:
    class ArtistBlocked:
        def evaluate(self, _entry, _track):
            if expected_stage != "STRICT":
                return SelectionDecision.reject("ARTIST_REPETITION")
            return None

    database, session_id = _database(tmp_path / f"scored-{expected_stage}.db")
    if expected_stage == "TRACK_DISTANCE":
        repository = PartyPlayerRepository(database)
        now = datetime(2026, 7, 27, 12, 0)
        for track_id in (1, 2, 3):
            _played(repository, session_id, track_id, now + timedelta(minutes=track_id))
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        recent_track_limit=25 if expected_stage == "TRACK_DISTANCE" else 0,
        randomizer=random.Random(7),
    )

    selected = selector.select(TrackSelectionService((ArtistBlocked(),)))

    assert selected is not None
    assert selector.last_rationale is not None
    assert selector.last_rationale.relaxation_stage == expected_stage
    selected_evaluation = next(
        item
        for item in selector.last_rationale.evaluated_candidates
        if item.candidate.track_id == selected.id and item.accepted
    )
    assert [rule.rule_id for rule in selected_evaluation.rules[-2:]] == [
        "selection.play_count",
        "selection.rating",
    ]


def test_empty_queue_does_not_add_track_requiring_suitability_approval(
    tmp_path: Path,
) -> None:
    database, session_id = _database(tmp_path / "queue-approval-required.db")
    tracks = TrackRepository(database)
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        randomizer=random.Random(7),
    )
    service = QueueService(
        PartyPlayerRepository(database),
        tracks,
        session_id,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
        automatic_selection=selector,
        selection_service=TrackSelectionService(
            (TrackSuitabilityService(TrackSuitabilityRepository(database)),)
        ),
    )

    assert service.get_next_candidate() is None
    assert selector.last_relaxation_stage == "NO_SAFE_CANDIDATE"
    assert service.entries() == []


def test_selection_logs_and_exposes_used_relaxation_stage(
    tmp_path: Path,
    caplog,
) -> None:
    class ArtistDistanceRule:
        def evaluate(self, _entry, _track):
            return SelectionDecision.reject("ARTIST_REPETITION")

    database, _session_id = _database(tmp_path / "relaxation.db")
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(2),
    )

    with caplog.at_level(logging.WARNING):
        selected = selector.select(TrackSelectionService((ArtistDistanceRule(),)))

    assert selected is not None
    assert selector.last_relaxation_stage == "ARTIST_DISTANCE"
    assert "Regelentspannung ARTIST_DISTANCE" in caplog.text


def test_selection_logs_bounded_structured_decision_fields(tmp_path: Path, caplog) -> None:
    database, _session_id = _database(tmp_path / "structured-selection-log.db")
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        randomizer=random.Random(2),
    )

    with caplog.at_level(logging.INFO):
        selected = selector.select(TrackSelectionService())

    assert selected is not None
    record = next(
        record
        for record in caplog.records
        if record.getMessage() == "Automatische Auswahlentscheidung"
    )
    assert record.selection_context_id  # type: ignore[attr-defined]
    assert record.selection_outcome == "ACCEPTED"  # type: ignore[attr-defined]
    assert record.reason_code == "SELECTED"  # type: ignore[attr-defined]
    assert record.relaxation_stage == "STRICT"  # type: ignore[attr-defined]


def test_local_emergency_playlist_is_last_stage_and_keeps_hard_blocks(
    tmp_path: Path,
) -> None:
    class BlockEmergency:
        def evaluate(self, _entry, track):
            if track.id == 3:
                return SelectionDecision.reject("BLOCKED_TRACK")
            return None

    database, _session_id = _database(tmp_path / "emergency.db")
    emergency_file = tmp_path / "three.mp3"
    emergency_file.write_bytes(b"local emergency audio")
    tracks = TrackRepository(database)
    emergency = LocalEmergencyPlaylistService(
        tracks,
        FileAvailabilityService(network_retry_delay_seconds=0),
        [3],
    )
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        emergency_playlist=emergency,
    )

    selected = selector.select_emergency(TrackSelectionService())
    assert selected is not None
    assert selected.id == 3
    assert selector.last_relaxation_stage == "EMERGENCY_PLAYLIST"

    assert selector.select_emergency(TrackSelectionService((BlockEmergency(),))) is None
    assert selector.last_relaxation_stage == "NO_SAFE_CANDIDATE"


def test_playlist_supply_never_uses_automatic_emergency_fallback(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "playlist-emergency.db")
    (tmp_path / "three.mp3").write_bytes(b"emergency audio")
    tracks = TrackRepository(database)
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        emergency_playlist=LocalEmergencyPlaylistService(tracks, FileAvailabilityService(), [3]),
        playlist_id_provider=lambda: 999,
    )
    assert selector.select(TrackSelectionService()) is None
    assert selector.preview(TrackSelectionService(), 3).steps == ()
    # Explicit emergency operation remains independent of the automatic supply.
    emergency = selector.select_emergency(TrackSelectionService())
    assert emergency is not None and emergency.id == 3


def test_playlist_supply_keeps_play_count_rules_instead_of_entry_order(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "playlist-rules.db")
    saved = SavedQueueRepository(database).save(
        "Vorrat", [SavedQueueEntry(1, 1), SavedQueueEntry(2, 2)]
    )
    _played(PartyPlayerRepository(database), session_id, 1, datetime(2026, 7, 27, 12, 0))
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        playlist_id_provider=lambda: saved.saved_queue_id,
    )
    chosen = selector.select(TrackSelectionService())
    assert chosen is not None and chosen.id == 2
    assert selector.preview(TrackSelectionService(), 1).steps[0].track_id == 2


def test_playlist_supply_cues_follow_selected_playlist_in_preview_and_refill(
    tmp_path: Path,
) -> None:
    from party_player.cue_points import CuePointRepository, CuePointService

    database, session_id = _database(tmp_path / "supply-cues.db")
    tracks = TrackRepository(database)
    party = PartyPlayerRepository(database)
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET duration_seconds=180")
    cues = CuePointService(CuePointRepository(database), 7.0)
    track = tracks.get(1)
    assert track is not None
    cues.save_manual(track, 1.0, 170.0, 7.0)
    repository = SavedQueueRepository(database)
    playlists = [
        repository.save("Event A", [SavedQueueEntry(1, 1, 2.0, 150.0, 6.0, "snapshot")]),
        repository.save("Event B", [SavedQueueEntry(1, 1, 10.0, 160.0, 9.0, "snapshot")]),
    ]
    selected_id = playlists[0].saved_queue_id
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        playlist_id_provider=lambda: selected_id,
    )
    rules = TrackSelectionService()
    queue = QueueService(
        party,
        tracks,
        session_id,
        cue_points=cues,
        selection_service=rules,
        automatic_selection=selector,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
    )
    for saved in playlists:
        selected_id = saved.saved_queue_id
        queue = QueueService(
            party,
            tracks,
            party.create_session(saved.name).session_id,
            cue_points=cues,
            selection_service=rules,
            automatic_selection=selector,
            empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
        )
        preview = queue.preview_automatic_selection(1)
        snapshot = preview.steps[0].cue_snapshot
        assert snapshot == saved.entries[0]
        assert queue.automatic_preview_is_current(preview)
        added = queue.get_next_candidate()
        assert added is not None and added.source is QueueSource.AUTOMATIC
        assert (added.cue_in_override, added.cue_out_override, added.fade_duration_override) == (
            snapshot.cue_in,
            snapshot.cue_out,
            snapshot.fade_duration,
        )
        assert added.cue_override_source == "snapshot"
        queue.remove(added.queue_id)
    assert cues.get(1).manual_cue_in == 1.0
    assert repository.get(playlists[0].saved_queue_id) == playlists[0]
    assert repository.get(playlists[1].saved_queue_id) == playlists[1]
    selected_id = playlists[0].saved_queue_id
    preview = selector.preview(rules, 1)
    selected_id = playlists[1].saved_queue_id
    assert not queue.automatic_preview_is_current(preview)
    selector._playlist_id_provider = None
    catalog_preview = selector.preview(rules, 1)
    assert catalog_preview.steps[0].cue_snapshot is None
    assert not catalog_preview.steps[0].rationale.warnings


@pytest.mark.parametrize(
    ("cue_in", "cue_out", "fade", "expected", "message"),
    [
        (None, None, None, None, "Keine Playlist-Cue-Werte"),
        (2.0, None, None, (2.0, None, None), "Fehlende Playlist-Cue-Felder"),
        (80.0, 70.0, 5.0, None, "Ungültiger Playlist-Cue-Snapshot"),
        (2.0, 200.0, 5.0, None, "Ungültiger Playlist-Cue-Snapshot"),
        (float("inf"), 170.0, 5.0, None, "Ungültiger Playlist-Cue-Snapshot"),
    ],
)
def test_playlist_supply_cue_fallback_is_safe_and_visible(
    tmp_path: Path,
    cue_in,
    cue_out,
    fade,
    expected,
    message: str,
    caplog,
) -> None:
    database, session_id = _database(tmp_path / "supply-fallback.db")
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET duration_seconds=180")
    saved = SavedQueueRepository(database).save(
        "Event", [SavedQueueEntry(1, 1, cue_in, cue_out, fade, "snapshot")]
    )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        playlist_id_provider=lambda: saved.saved_queue_id,
    )
    step = selector.preview(TrackSelectionService(), 1).steps[0]
    assert message in step.rationale.warnings[0]
    if expected is None:
        assert step.cue_snapshot is None
    else:
        assert step.cue_snapshot is not None
        assert (
            step.cue_snapshot.cue_in,
            step.cue_snapshot.cue_out,
            step.cue_snapshot.fade_duration,
        ) == expected
    queue = QueueService(
        PartyPlayerRepository(database),
        TrackRepository(database),
        session_id,
        automatic_selection=selector,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
    )
    added = queue.get_next_candidate()
    assert added is not None
    assert (added.cue_in_override, added.cue_out_override, added.fade_duration_override) == (
        expected if expected is not None else (None, None, None)
    )
    assert message in caplog.text


def test_playlist_supply_cues_are_used_by_existing_short_track_rule(tmp_path: Path) -> None:
    from party_player.cue_points import CuePointRepository, CuePointService
    from party_player.enums import ShortTrackPolicy
    from party_player.short_track_policy import ShortTrackSelectionRule

    database, _session_id = _database(tmp_path / "supply-short-cues.db")
    with database.connect() as connection:
        connection.execute("UPDATE tracks SET duration_seconds=180")
    saved = SavedQueueRepository(database).save(
        "Event",
        [
            SavedQueueEntry(1, 1, 2.0, 20.0, 5.0, "snapshot"),
            SavedQueueEntry(2, 2, 10.0, 160.0, 6.0, "snapshot"),
            SavedQueueEntry(2, 3, 10.0, 20.0, 5.0, "snapshot"),
        ],
    )
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
        playlist_id_provider=lambda: saved.saved_queue_id,
    )
    rules = TrackSelectionService(
        (
            ShortTrackSelectionRule(
                CuePointService(CuePointRepository(database), 7.0),
                policy=ShortTrackPolicy.MANUAL_ONLY,
            ),
        )
    )
    preview = selector.preview(rules, 2)
    assert [step.track_id for step in preview.steps] == [2]
    assert preview.steps[0].cue_snapshot == saved.entries[1]
    assert preview.completion_rationale is not None
    assert any(
        item.reason_code == "SHORT_TRACK_MANUAL_ONLY"
        for item in preview.completion_rationale.exclusion_summary
    )
    selected = selector.select(rules)
    assert selected is not None and selected.id == 2


def test_source_resolution_marks_only_automatic_emergency_as_fallback(tmp_path: Path) -> None:
    class BlockAutomaticCatalog:
        def evaluate(self, entry, _track):
            if entry.source is QueueSource.AUTOMATIC:
                return SelectionDecision.reject("BLOCKED_TRACK")
            return None

    database, session_id = _database(tmp_path / "resolved-emergency-fallback.db")
    emergency_file = tmp_path / "three.mp3"
    emergency_file.write_bytes(b"local emergency audio")
    tracks = TrackRepository(database)
    selector = AutomaticSelectionService(
        tracks,
        AutomaticSelectionHistory(database),
        emergency_playlist=LocalEmergencyPlaylistService(
            tracks,
            FileAvailabilityService(network_retry_delay_seconds=0),
            [3],
        ),
    )
    service = QueueService(
        PartyPlayerRepository(database),
        tracks,
        session_id,
        empty_queue_policy=EmptyQueuePolicy.AUTOMATIC_SELECTION,
        automatic_selection=selector,
        selection_service=TrackSelectionService((BlockAutomaticCatalog(),)),
    )

    candidate = service.get_next_candidate()

    assert candidate is not None and candidate.source is QueueSource.EMERGENCY
    resolution = service.last_source_resolution
    assert resolution is not None
    assert resolution.selected_source is SelectionSourceClass.EMERGENCY
    assert resolution.reason is SourceResolutionReason.AUTOMATIC_EMERGENCY_FALLBACK
    assert resolution.automatic_required
    assert resolution.emergency_fallback
    assert selector.last_rationale is not None
    assert resolution.context.context_id == selector.last_rationale.context_id


def test_emergency_playlist_exposes_timestamped_readiness_and_rejection_reasons(
    tmp_path: Path,
) -> None:
    database, _session_id = _database(tmp_path / "emergency-validation.db")
    local_file = tmp_path / "three.mp3"
    local_file.write_bytes(b"local emergency audio")
    events: list[tuple[str, dict[str, object]]] = []

    emergency = LocalEmergencyPlaylistService(
        TrackRepository(database),
        FileAvailabilityService(network_retry_delay_seconds=0),
        [999, 3, 3],
        audit=lambda code, details: events.append((code, details)),
    )

    validation = emergency.validation()
    assert validation.ready
    assert validation.primary_track_id == 3
    assert validation.accepted_track_ids == (3,)
    assert [(issue.track_id, issue.code) for issue in validation.issues] == [(999, "TRACK_MISSING")]
    assert validation.validated_at
    assert events[0][0] == "EMERGENCY_PLAYLIST_VALIDATED"
    assert events[0][1]["ready"] is True


def test_emergency_playlist_rejects_track_outside_approved_ssd_root(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "emergency-storage.db")
    policy = EmergencyStoragePolicy(
        [tmp_path / "approved"],
        drive_classifier=lambda _path: EmergencyDriveKind.FIXED,
    )

    emergency = LocalEmergencyPlaylistService(
        TrackRepository(database),
        FileAvailabilityService(network_retry_delay_seconds=0),
        [3],
        storage_policy=policy,
    )

    assert not emergency.validation().ready
    assert emergency.validation().issues[0].code == "OUTSIDE_APPROVED_LOCAL_SSD_ROOT"


def test_emergency_media_roles_are_separate_and_only_break_music_can_loop(
    tmp_path: Path,
) -> None:
    database, _session_id = _database(tmp_path / "emergency-roles.db")
    for name in ("one.mp3", "two.mp3", "three.mp3"):
        (tmp_path / name).write_bytes(b"local emergency audio")
    emergency = LocalEmergencyPlaylistService(
        TrackRepository(database),
        FileAvailabilityService(network_retry_delay_seconds=0),
        [1],
        media_track_ids={
            EmergencyMediaType.BREAK_MUSIC: [2],
            EmergencyMediaType.JINGLE: [3],
            EmergencyMediaType.ANNOUNCEMENT: [],
        },
    )

    assert [track.id for track in emergency.candidates()] == [1]
    assert [track.id for track in emergency.candidates(EmergencyMediaType.BREAK_MUSIC)] == [2]
    assert [track.id for track in emergency.candidates(EmergencyMediaType.JINGLE)] == [3]
    entries = emergency.media_entries()
    assert [(entry.media_type, entry.track.id, entry.loop_allowed) for entry in entries] == [
        (EmergencyMediaType.PRIMARY, 1, False),
        (EmergencyMediaType.BREAK_MUSIC, 2, True),
        (EmergencyMediaType.JINGLE, 3, False),
    ]
    assert emergency.loop_allowed(EmergencyMediaType.BREAK_MUSIC)
    assert not emergency.loop_allowed(EmergencyMediaType.PRIMARY)
    assert not emergency.loop_allowed(EmergencyMediaType.JINGLE)
    assert not emergency.loop_allowed(EmergencyMediaType.ANNOUNCEMENT)
    accepted = dict(emergency.validation().accepted_media)
    assert accepted[EmergencyMediaType.PRIMARY] == (1,)
    assert accepted[EmergencyMediaType.BREAK_MUSIC] == (2,)


def test_no_safe_candidate_is_exposed_when_every_stage_is_empty(tmp_path: Path) -> None:
    database, _session_id = _database(tmp_path / "no-safe.db")
    selector = AutomaticSelectionService(
        TrackRepository(database),
        AutomaticSelectionHistory(database),
    )

    class HardBlock:
        def evaluate(self, _entry, _track):
            return SelectionDecision.reject("BLOCKED_TRACK")

    assert selector.select(TrackSelectionService((HardBlock(),))) is None
    assert selector.last_relaxation_stage == "NO_SAFE_CANDIDATE"
    assert selector.last_rationale is not None
    assert selector.last_rationale.outcome is SelectionOutcome.NO_SAFE_CANDIDATE
    assert selector.last_rationale.decision_reason_code == "NO_SAFE_CANDIDATE"
    assert all(
        candidate.decision_category is CandidateDecisionCategory.EXCLUDED
        for candidate in selector.last_rationale.evaluated_candidates
    )


def test_empty_queue_can_repeat_current_saved_playlist(tmp_path: Path) -> None:
    database, session_id = _database(tmp_path / "repeat-playlist.db")
    saved_repository = SavedQueueRepository(database)
    saved = saved_repository.save(
        "Current",
        [
            SavedQueueEntry(2, 1, 4.0, 120.0, 5.0, "snapshot"),
            SavedQueueEntry(3, 2),
        ],
    )
    repository = PartyPlayerRepository(database)
    repository.set_selected_playlist(session_id, saved.saved_queue_id)

    def entries() -> list[SavedQueueEntry]:
        selected_id = repository.selected_playlist_id(session_id)
        restored = saved_repository.get(selected_id) if selected_id is not None else None
        return list(restored.entries) if restored is not None else []

    service = QueueService(
        repository,
        TrackRepository(database),
        session_id,
        empty_queue_policy=EmptyQueuePolicy.REPEAT_CURRENT_PLAYLIST,
        repeat_playlist_entries=entries,
    )

    candidate = service.get_next_candidate()

    assert candidate is not None
    assert candidate.track_id == 2
    assert candidate.source is QueueSource.PLAYLIST
    assert candidate.cue_in_override == 4.0
    assert [entry.track_id for entry in service.entries()] == [2, 3]
