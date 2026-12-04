@{
    gui = @(
        "tests/test_gui_layout_policy.py"
        "tests/test_ui_theme.py"
        "tests/test_compact_deck_panel.py"
        "tests/test_window_geometry.py"
        "tests/test_gui_event_dispatcher.py"
    )
    audio_playback = @(
        "tests/test_cue_points.py"
        "tests/test_cue_point_controller.py"
        "tests/test_cue_estimation.py"
        "tests/test_cue_analysis_service.py"
        "tests/test_cue_analysis_result.py"
        "tests/test_audio_analysis_backend.py"
        "tests/test_ffmpeg_analysis_backend.py"
        "tests/test_transition_controller.py"
        "tests/test_audio_backend_factory.py"
        "tests/test_deck_and_crossfader.py"
        "tests/test_vlc_backend.py"
    )
    automatic_selection = @(
        "tests/test_automatic_selection.py"
        "tests/test_track_selection.py"
        "tests/test_track_suitability.py"
    )
    database_and_backup = @(
        "tests/test_database_maintenance.py"
        "tests/test_metadata_persistence.py"
        "tests/test_queue_and_session.py"
        "tests/test_database.py"
        "tests/test_backup_service.py"
        "tests/test_restore_pipeline.py"
    )
}
