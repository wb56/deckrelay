import importlib
import inspect
from dataclasses import replace

import pytest

import party_player.ui.main_window as main_window_module

from party_player.ui.main_window import (
    MainWindow,
    _center_panel_grid_options,
    _compact_mixer_visible,
    _compact_live_rows,
    _compact_preparation_container_grid_options,
    _compact_preparation_rows,
    _diagnostic_toggle_text,
    _automatic_help_text,
    _initial_catalog_pool_target,
    _main_layout_spacing,
    _mixer_container_grid_options,
    _optionmenu_changes,
    _presentation_header_grid_options,
    _queue_model_count,
    _queue_pool_size,
    _workspace_content,
)
from party_player.ui.compact_deck_presentation import compact_deck_presentation
from party_player.ui.mixer_panel import MixerPanel
from party_player.controllers.main_controller import EmergencyDashboardViewModel
from party_player.enums import DeckState
from party_player.models import Deck, QueueStats, Track
from party_player.presentation import (
    GlobalStatusState,
    PresentationState,
    ResolvedPresentation,
    Workspace,
)


LAYOUT_POLICY_FUNCTION_NAMES = (
    "_center_panel_grid_options",
    "_presentation_header_grid_options",
    "_mixer_container_grid_options",
    "_compact_preparation_container_grid_options",
    "_workspace_content",
    "_compact_mixer_visible",
    "_compact_live_rows",
    "_compact_preparation_rows",
)

VIRTUALIZED_ROW_POLICY_FUNCTION_NAMES = (
    "_initial_catalog_pool_target",
    "_queue_pool_size",
    "_queue_model_count",
)


class Disposable:
    def __init__(self) -> None:
        self.dispose_count = 0

    def dispose(self) -> None:
        self.dispose_count += 1


class Closable:
    def close(self) -> None:
        pass


class GridDouble:
    def __init__(self) -> None:
        self.rows: dict[int, dict[str, int]] = {}

    def grid_rowconfigure(self, row: int, **values: int) -> None:
        self.rows[row] = values


class RemovableGridDouble:
    def __init__(self) -> None:
        self.remove_count = 0

    def grid_remove(self) -> None:
        self.remove_count += 1


class SplitControllerDouble:
    def __init__(self) -> None:
        self.saved: list[float] = []

    def set_workspace_catalog_ratio(self, ratio: float) -> None:
        self.saved.append(ratio)


class FocusDouble:
    def __init__(self) -> None:
        self.focus_count = 0

    def focus_set(self) -> None:
        self.focus_count += 1


class ConfigureDouble:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def configure(self, **values: object) -> None:
        self.values.update(values)


class MixerValueDouble(ConfigureDouble):
    def __init__(self) -> None:
        super().__init__()
        self.value: object = None
        self.selected = False

    def set(self, value: object) -> None:
        self.value = value

    def get(self) -> object:
        return self.value

    def select(self) -> None:
        self.selected = True

    def deselect(self) -> None:
        self.selected = False


class MappedGridDouble:
    def __init__(self, *, mapped: bool) -> None:
        self.mapped = mapped

    def grid(self, **_values: object) -> None:
        self.mapped = True

    def grid_remove(self) -> None:
        self.mapped = False

    def winfo_ismapped(self) -> bool:
        return self.mapped


@pytest.mark.parametrize(
    "changes,attention,summary",
    [
        ({}, False, "Normalbetrieb · Notfallmedien bereit"),
        ({"media_ready": False}, False, "⚠ Notfallmedien nicht bereit"),
        ({"system_state": "DEGRADED", "reason": "Deck ausgefallen"}, True, "Deck ausgefallen"),
        ({"deck_a_health": "FAILED"}, True, "⚠"),
        ({"deck_b_health": "FAILED"}, True, "⚠"),
        ({"audio_state": "device_lost"}, True, "⚠"),
        ({"current_action": "REPAIR_DECK_A"}, True, "REPAIR_DECK_A"),
    ],
)
def test_emergency_summary_and_disclosure_follow_cached_state(
    changes: dict[str, object], attention: bool, summary: str
) -> None:
    dashboard = EmergencyDashboardViewModel(
        "NORMAL",
        "Bereit",
        "HEALTHY",
        "HEALTHY",
        "lokal",
        "lokal",
        "normal",
        True,
        "Medien geprüft",
        "Keine",
        "OK",
    )
    window = object.__new__(MainWindow)
    window._emergency_summary_label = ConfigureDouble()
    window._emergency_dashboard_label = ConfigureDouble()
    window._emergency_toggle = ConfigureDouble()
    window._emergency_body = MappedGridDouble(mapped=False)
    window._emergency_expanded = False
    window._emergency_attention = False

    window.show_emergency_dashboard(replace(dashboard, **changes))

    assert summary in window._emergency_summary_label.values["text"]
    assert window._emergency_body.mapped is attention
    assert window._emergency_toggle.values["state"] == ("disabled" if attention else "normal")
    assert "Quelle A: lokal" in window._emergency_dashboard_label.values["text"]
    window._toggle_emergency_panel()
    assert window._emergency_body.mapped is True
    window._toggle_emergency_panel()
    assert window._emergency_body.mapped is attention

    # Returning to normal must not close controls under the operator's pointer.
    window._emergency_expanded = True
    window.show_emergency_dashboard(dashboard)
    assert window._emergency_body.mapped is True
    assert window._emergency_toggle.values["state"] == "normal"
    window._toggle_emergency_panel()
    assert window._emergency_body.mapped is False


def test_technical_emergency_details_are_independent_of_actions() -> None:
    class PackedLabel(ConfigureDouble):
        mapped = False

        def pack(self, **_values: object) -> None:
            self.mapped = True

        def pack_forget(self) -> None:
            self.mapped = False

    window = object.__new__(MainWindow)
    window._emergency_details_expanded = False
    window._emergency_dashboard_label = PackedLabel()
    window._emergency_details_toggle = ConfigureDouble()
    window._emergency_dashboard_label.configure(text="cached status")

    window._toggle_emergency_details()
    assert window._emergency_dashboard_label.mapped
    assert "ausblenden" in window._emergency_details_toggle.values["text"]
    window._toggle_emergency_details()
    assert not window._emergency_dashboard_label.mapped
    assert window._emergency_dashboard_label.values["text"] == "cached status"


def mixer_component_double(*, mapped: bool) -> MixerPanel:
    panel = object.__new__(MixerPanel)
    panel.body = MappedGridDouble(mapped=mapped)
    return panel


def test_mixer_component_renders_controls_without_emitting_commands() -> None:
    panel = object.__new__(MixerPanel)
    panel._render_cache = {}
    panel._updating = False
    panel.crossfader = MixerValueDouble()
    panel.crossfader_label = ConfigureDouble()
    panel.master = MixerValueDouble()
    panel.master_label = ConfigureDouble()
    panel.mute_button = ConfigureDouble()
    panel.fade_duration = MixerValueDouble()
    panel.fade_duration_label = ConfigureDouble()
    panel.fade_stop_switch = MixerValueDouble()

    panel.render_mixer(0.25, 0.8)
    panel.render_fade_settings(7.0, True)

    assert panel.crossfader.value == 0.25
    assert panel.crossfader_label.values["text"] == "Crossfader · 25%"
    assert panel.master.value == 0.8
    assert panel.master_label.values["text"] == "Master 80%"
    assert panel.mute_button.values["text"] == "Stumm"
    assert panel.fade_duration.value == 7.0
    assert panel.fade_duration_label.values["text"] == "7 s"
    assert panel.fade_stop_switch.selected is True


def test_mixer_component_emits_explicit_presentation_values() -> None:
    crossfades: list[float] = []
    masters: list[float] = []
    panel = object.__new__(MixerPanel)
    panel._updating = False
    panel._on_crossfade = crossfades.append
    panel._on_master = masters.append

    panel.emit_crossfade(0.4)
    panel.emit_master(0.6)

    assert crossfades == [0.4]
    assert masters == [0.6]


def test_preparation_mixer_omits_automatic_adjust_action_in_both_layouts() -> None:
    signature = inspect.signature(MixerPanel.__init__)
    source = inspect.getsource(MixerPanel.__init__)

    assert "on_automatic_plan" not in signature.parameters
    assert "Automatik anpassen…" not in source


def test_queue_keeps_new_automatic_preview_action() -> None:
    source = inspect.getsource(MainWindow.show_automatic_status)

    assert '"Neue Automatik…"' in source
    assert "_show_automatic_preview" in inspect.getsource(MainWindow._show_automatic_preview)


@pytest.mark.parametrize(
    "state,menu,retry,confirm",
    [
        ("normal", "normal", "disabled", "disabled"),
        ("device_lost", "normal", "normal", "disabled"),
        ("ready_for_confirmation", "disabled", "disabled", "normal"),
    ],
)
def test_audio_device_recovery_controls(state: str, menu: str, retry: str, confirm: str) -> None:
    window = object.__new__(MainWindow)
    window._audio_device_menu = ConfigureDouble()
    window._audio_device_retry_button = ConfigureDouble()
    window._audio_device_confirm_button = ConfigureDouble()
    window._audio_device_recovery_label = ConfigureDouble()
    window._presentation_status = GlobalStatusState()
    window._render_global_status = lambda: None
    window._force_live_workspace = lambda _reason: None

    MainWindow.show_audio_device_recovery(window, state, "Audio-Recovery")

    assert window._audio_device_menu.values["state"] == menu
    assert window._audio_device_retry_button.values["state"] == retry
    assert window._audio_device_confirm_button.values["state"] == confirm


class GridConfigureDouble:
    def __init__(self) -> None:
        self.grid_values: dict[str, object] = {}

    def grid_configure(self, **values: object) -> None:
        self.grid_values.update(values)


class PreparationGridDouble(GridConfigureDouble):
    def __init__(self) -> None:
        super().__init__()
        self.columns: dict[int, dict[str, object]] = {}

    def grid_columnconfigure(self, column: int, **values: object) -> None:
        self.columns[column] = values


class TooltipDouble:
    def __init__(self) -> None:
        self.text = ""

    def set_text(self, text: str) -> None:
        self.text = text


def test_initial_catalog_pool_is_bounded_and_reuses_existing_rows() -> None:
    assert _initial_catalog_pool_target(50, 0) == 10
    assert _initial_catalog_pool_target(10, 0) == 10


@pytest.mark.parametrize(
    ("total", "existing", "initial", "expected"),
    (
        (0, 0, 10, 0),
        (5, 0, 10, 5),
        (5, 8, 10, 5),
        (10, 0, 10, 10),
        (20, 10, 10, 10),
        (12, 12, 10, 12),
        (50, 0, 7, 7),
        (0, 0, 0, 0),
        (-5, -2, -3, -5),
        (10**100, 10**99, 10**98, 10**99),
    ),
)
def test_initial_catalog_pool_target_characterizes_existing_formula(
    total: int, existing: int, initial: int, expected: int
) -> None:
    assert _initial_catalog_pool_target(total, existing, initial) == expected


def test_initial_catalog_pool_target_signature_remains_stable() -> None:
    assert inspect.signature(_initial_catalog_pool_target) == inspect.Signature(
        parameters=(
            inspect.Parameter("total", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int),
            inspect.Parameter("existing", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int),
            inspect.Parameter(
                "initial",
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=10,
                annotation=int,
            ),
        ),
        return_annotation=int,
    )


def test_main_layout_spacing_uses_only_two_stable_size_classes() -> None:
    assert _main_layout_spacing(1180) == (8, 4, 6)
    assert _main_layout_spacing(1349) == (8, 4, 6)
    assert _main_layout_spacing(1350) == (16, 8, 8)
    assert _main_layout_spacing(1920) == (16, 8, 8)
    assert _initial_catalog_pool_target(50, 24) == 24


@pytest.mark.parametrize(
    ("policy", "compact", "expected"),
    (
        (
            _center_panel_grid_options,
            True,
            {
                "row": 1,
                "column": 0,
                "columnspan": 3,
                "padx": 16,
                "pady": (4, 10),
                "sticky": "nsew",
            },
        ),
        (
            _center_panel_grid_options,
            False,
            {
                "row": 1,
                "column": 1,
                "columnspan": 1,
                "padx": 8,
                "pady": 8,
                "sticky": "nsew",
            },
        ),
        (
            _presentation_header_grid_options,
            True,
            {
                "row": 0,
                "column": 0,
                "columnspan": 2,
                "padx": (16, 8),
                "pady": (4, 2),
                "sticky": "ew",
            },
        ),
        (
            _presentation_header_grid_options,
            False,
            {
                "row": 0,
                "column": 1,
                "columnspan": 1,
                "padx": 8,
                "pady": (6, 3),
                "sticky": "ew",
            },
        ),
        (
            _mixer_container_grid_options,
            True,
            {
                "row": 2,
                "column": 0,
                "columnspan": 3,
                "padx": 16,
                "pady": (0, 8),
                "sticky": "ew",
            },
        ),
        (
            _mixer_container_grid_options,
            False,
            {
                "row": 2,
                "column": 0,
                "columnspan": 3,
                "padx": 16,
                "pady": (8, 16),
                "sticky": "ew",
            },
        ),
    ),
)
def test_layout_grid_options_are_fully_characterized(
    policy: object, compact: bool, expected: dict[str, object]
) -> None:
    assert callable(policy)
    assert policy(compact) == expected


def test_mixer_disclosure_toggle_restores_panel_from_explicit_state() -> None:
    window = object.__new__(MainWindow)
    window._mixer_expanded = True
    window._mixer_component = mixer_component_double(mapped=True)
    window._mixer_panel = window._mixer_component.body
    window._presentation_coordinator = None
    window._render_overlay = lambda: None

    window._toggle_mixer_panel()
    assert window._mixer_expanded is False
    assert window._mixer_panel.mapped is False

    window._toggle_mixer_panel()
    assert window._mixer_expanded is True
    assert window._mixer_panel.mapped is True


def test_workspace_switch_does_not_replace_hidden_mixer_preference() -> None:
    window = object.__new__(MainWindow)
    window._mixer_expanded = False
    window._mixer_component = mixer_component_double(mapped=False)
    window._mixer_panel = window._mixer_component.body

    window._render_mixer_panel(Workspace.PREPARATION)
    assert window._mixer_panel.mapped is True
    assert window._mixer_expanded is False

    window._render_mixer_panel(Workspace.LIVE)
    assert window._mixer_panel.mapped is False
    assert window._mixer_expanded is False


def test_workspace_switch_preserves_visible_mixer_preference() -> None:
    window = object.__new__(MainWindow)
    window._mixer_expanded = True
    window._mixer_component = mixer_component_double(mapped=True)
    window._mixer_panel = window._mixer_component.body

    window._render_mixer_panel(Workspace.PREPARATION)
    window._render_mixer_panel(Workspace.LIVE)

    assert window._mixer_expanded is True
    assert window._mixer_panel.mapped is True


def test_large_compact_remapping_preserves_visible_mixer_preference() -> None:
    window = object.__new__(MainWindow)
    window._mixer_expanded = True
    window._mixer_component = mixer_component_double(mapped=True)
    window._mixer_panel = window._mixer_component.body

    window._mixer_panel.grid_remove()
    window._render_mixer_panel(Workspace.LIVE)

    assert window._mixer_expanded is True
    assert window._mixer_panel.mapped is True


def test_temporary_layout_visibility_does_not_mark_hidden_mixer_visible() -> None:
    window = object.__new__(MainWindow)
    window._mixer_expanded = False
    window._mixer_component = mixer_component_double(mapped=False)
    window._mixer_panel = window._mixer_component.body

    window._mixer_panel.grid()
    window._render_mixer_panel(Workspace.LIVE)

    assert window._mixer_expanded is False
    assert window._mixer_panel.mapped is False


def test_compact_jingle_pads_temporarily_use_mixer_footer_space() -> None:
    assert _compact_mixer_visible(overlays_expanded=False) is True
    assert _compact_mixer_visible(overlays_expanded=True) is False


def test_compact_jingle_disclosure_precedes_flexible_queue_rows() -> None:
    assert _compact_live_rows() == {
        "decks": 0,
        "crossfader": 1,
        "overlays": 2,
        "queue_header": 3,
        "queue_toolbar": 4,
        "directory_progress": 5,
        "queue": 6,
    }


def test_compact_preparation_rows_are_fully_characterized() -> None:
    assert _compact_preparation_rows() == {
        "live_status": 0,
        "search": 1,
        "summary": 2,
        "catalog": 3,
        "tools": 4,
        "progress": 5,
        "playlist": 6,
    }


def test_compact_preparation_uses_the_center_cell_without_horizontal_span() -> None:
    options = _compact_preparation_container_grid_options()

    assert options == {
        "row": 1,
        "column": 1,
        "padx": 8,
        "pady": (4, 8),
        "sticky": "nsew",
    }


def test_workspace_content_selects_preparation_in_both_presentations() -> None:
    assert _workspace_content(ResolvedPresentation.LARGE, Workspace.PREPARATION) == "preparation"
    assert _workspace_content(ResolvedPresentation.COMPACT, Workspace.PREPARATION) == "preparation"


def test_workspace_content_keeps_both_live_presentations_unchanged() -> None:
    assert _workspace_content(ResolvedPresentation.LARGE, Workspace.LIVE) == "large_live"
    assert _workspace_content(ResolvedPresentation.COMPACT, Workspace.LIVE) == "compact_live"


def test_all_layout_policies_remain_importable_from_main_window() -> None:
    assert all(callable(getattr(main_window_module, name)) for name in LAYOUT_POLICY_FUNCTION_NAMES)


@pytest.mark.parametrize(
    ("policy", "args"),
    (
        (_center_panel_grid_options, (True,)),
        (_presentation_header_grid_options, (True,)),
        (_mixer_container_grid_options, (True,)),
        (_compact_preparation_container_grid_options, ()),
        (_compact_live_rows, ()),
        (_compact_preparation_rows, ()),
    ),
)
def test_dict_layout_policies_return_fresh_instances(
    policy: object, args: tuple[object, ...]
) -> None:
    assert callable(policy)
    first = policy(*args)
    second = policy(*args)

    assert first == second
    assert first is not second


@pytest.mark.parametrize(
    ("policy", "parameter_annotations", "return_annotation"),
    (
        (_center_panel_grid_options, {"compact": bool}, dict[str, object]),
        (_presentation_header_grid_options, {"compact": bool}, dict[str, object]),
        (_mixer_container_grid_options, {"compact": bool}, dict[str, object]),
        (_compact_preparation_container_grid_options, {}, dict[str, object]),
        (
            _workspace_content,
            {"resolved": ResolvedPresentation, "workspace": Workspace},
            str,
        ),
        (_compact_mixer_visible, {"overlays_expanded": bool}, bool),
        (_compact_live_rows, {}, dict[str, int]),
        (_compact_preparation_rows, {}, dict[str, int]),
    ),
)
def test_layout_policy_signatures_and_annotations_remain_stable(
    policy: object,
    parameter_annotations: dict[str, object],
    return_annotation: object,
) -> None:
    assert callable(policy)
    signature = inspect.signature(policy)

    assert {
        name: parameter.annotation for name, parameter in signature.parameters.items()
    } == parameter_annotations
    assert signature.return_annotation == return_annotation


class TestResponsiveLayoutPolicyExtractionContract:
    @staticmethod
    def _target_module() -> object:
        return importlib.import_module("party_player.ui.responsive_layout_policy")

    def test_target_module_exports_all_layout_policies(self) -> None:
        target_module = self._target_module()

        assert all(callable(getattr(target_module, name)) for name in LAYOUT_POLICY_FUNCTION_NAMES)

    def test_main_window_exports_identical_layout_policy_objects(self) -> None:
        target_module = self._target_module()

        for name in LAYOUT_POLICY_FUNCTION_NAMES:
            assert getattr(main_window_module, name) is getattr(target_module, name)

    @pytest.mark.parametrize(
        ("name", "args"),
        (
            ("_center_panel_grid_options", (True,)),
            ("_center_panel_grid_options", (False,)),
            ("_presentation_header_grid_options", (True,)),
            ("_presentation_header_grid_options", (False,)),
            ("_mixer_container_grid_options", (True,)),
            ("_mixer_container_grid_options", (False,)),
            ("_compact_preparation_container_grid_options", ()),
            ("_workspace_content", (ResolvedPresentation.LARGE, Workspace.PREPARATION)),
            ("_workspace_content", (ResolvedPresentation.COMPACT, Workspace.LIVE)),
            ("_compact_mixer_visible", (False,)),
            ("_compact_mixer_visible", (True,)),
            ("_compact_live_rows", ()),
            ("_compact_preparation_rows", ()),
        ),
    )
    def test_both_import_paths_return_identical_values(
        self, name: str, args: tuple[object, ...]
    ) -> None:
        target_module = self._target_module()

        assert getattr(main_window_module, name)(*args) == getattr(target_module, name)(*args)


def test_preparation_groups_switch_between_large_and_compact_without_recreation() -> None:
    window = object.__new__(MainWindow)
    window._mixer_panel = PreparationGridDouble()
    window._automatic_plan_status = GridConfigureDouble()
    window._preparation_status_group = GridConfigureDouble()
    window._preparation_mode_status = GridConfigureDouble()
    window._preparation_source_status = GridConfigureDouble()
    window._preparation_queue_status = GridConfigureDouble()
    window._preparation_automatic_status = GridConfigureDouble()
    window._preparation_playback_group = GridConfigureDouble()
    window._preparation_safety_group = GridConfigureDouble()
    window._preparation_emergency_group = GridConfigureDouble()
    window._overlay_panel = GridConfigureDouble()
    window._preparation_diagnostic_group = GridConfigureDouble()

    window._layout_preparation_content(compact=False)
    assert window._preparation_playback_group.grid_values["column"] == 0
    assert window._preparation_safety_group.grid_values["column"] == 1
    assert window._preparation_status_group.grid_values["columnspan"] == 2
    assert window._automatic_plan_status.grid_values["columnspan"] == 4

    window._layout_preparation_content(compact=True)
    groups = (
        window._preparation_playback_group,
        window._preparation_safety_group,
        window._preparation_emergency_group,
        window._overlay_panel,
        window._preparation_diagnostic_group,
    )
    assert [group.grid_values["row"] for group in groups] == [1, 2, 3, 4, 5]
    assert {group.grid_values["column"] for group in groups} == {0}
    assert window._preparation_status_group.grid_values["columnspan"] == 1
    assert window._automatic_plan_status.grid_values["columnspan"] == 4


def test_resize_schedules_only_presentation_work() -> None:
    window = object.__new__(MainWindow)
    resize_calls: list[tuple[object, str]] = []
    scheduled: list[object] = []
    window._schedule_cursor_restore = lambda: None
    window._schedule_window_geometry_save = lambda: None
    window._presentation_coordinator = type(
        "Coordinator",
        (),
        {"resize": lambda _self, size, reason: resize_calls.append((size, reason))},
    )()
    window._logical_client_size = lambda width, height: (width, height)
    window._responsive_layout_pending = False
    window.schedule = lambda _delay, callback: scheduled.append(callback)
    event = type("Event", (), {"widget": window, "width": 1200, "height": 800})()

    window._window_resized(event)

    assert resize_calls == [((1200, 800), "configure")]
    assert len(scheduled) == 1


def test_preparation_source_queue_and_automatic_status_are_updated_separately() -> None:
    window = object.__new__(MainWindow)
    window._queue_source_button = ConfigureDouble()
    window._queue_source_tooltip = TooltipDouble()
    window._queue_stats = ConfigureDouble()
    window._queue_stats_text = ""
    window._queue_stats_tooltip = TooltipDouble()
    window._automatic_status_label = ConfigureDouble()
    window._preparation_source_status = ConfigureDouble()
    window._preparation_queue_status = ConfigureDouble()
    window._preparation_automatic_status = ConfigureDouble()
    window._presentation_status = GlobalStatusState()
    window._render_global_status = lambda: None
    window._presentation_startup_guard = False
    window._force_live_workspace = lambda _reason: None

    window.show_queue_origin("Gastwünsche")
    window.show_queue_stats(QueueStats(18, 3600.0, 12, 2400.0))
    window.show_automatic_status("paused")

    assert window._preparation_source_status.values["text"] == "Quelle: Gastwünsche"
    assert window._preparation_queue_status.values["text"] == "Queue: 12 offene Titel"
    assert window._preparation_automatic_status.values["text"] == "Automatik: pausiert"


def test_ctrl_f_switches_compact_live_to_preparation_before_focusing() -> None:
    window = object.__new__(MainWindow)
    search = FocusDouble()
    selected: list[Workspace] = []
    scheduled: list[object] = []
    window._search = search
    window._presentation_coordinator = type(
        "Coordinator",
        (),
        {
            "state": PresentationState(
                resolved=ResolvedPresentation.COMPACT,
                workspace=Workspace.LIVE,
            )
        },
    )()
    window._select_workspace = selected.append
    window.schedule = lambda _delay, callback: scheduled.append(callback)

    MainWindow._focus_search(window)

    assert selected == [Workspace.PREPARATION]
    assert search.focus_count == 0
    scheduled[0]()
    assert search.focus_count == 1


def test_compact_safety_stop_targets_only_explicitly_on_air_decks() -> None:
    window = object.__new__(MainWindow)
    commands: list[tuple[str, str]] = []
    window._deck_on_air = {"A": False, "B": True}
    window._deck_action = lambda deck_id, action: commands.append((deck_id, action))

    MainWindow._stop_on_air_decks(window)

    assert commands == [("B", "stop")]


def test_active_analysis_does_not_reopen_removed_catalog_controls() -> None:
    window = object.__new__(MainWindow)
    toggle = ConfigureDouble()
    window._compact_analysis_expanded = False
    window._compact_analysis_toggle = toggle
    window._compact_layout_active = False
    window._presentation_coordinator = None

    MainWindow._expand_compact_analysis_for_active_job(window)

    assert window._compact_analysis_expanded is False
    assert toggle.values == {}


def test_legacy_compact_analysis_callback_opens_catalog_maintenance() -> None:
    window = object.__new__(MainWindow)
    toggle = ConfigureDouble()
    window._compact_analysis_expanded = True
    window._compact_analysis_toggle = toggle
    window._compact_layout_active = False
    opened: list[bool] = []
    window._open_catalog_maintenance = lambda: opened.append(True)

    MainWindow._toggle_compact_analysis(window)

    assert opened == [True]


def test_selected_playlist_does_not_replace_explicit_active_source() -> None:
    window = object.__new__(MainWindow)
    active_source = "Verzeichnis: Tanzmusik"
    window._presentation_status = GlobalStatusState(source=active_source)
    window._sync_playlist_equalizer_menu = lambda: None

    MainWindow._saved_queue_selected(window, "Nur zur Bearbeitung")

    assert window._presentation_status.source == active_source


def test_compact_layout_reassertion_uses_current_workspace_not_stale_callback_state() -> None:
    window = object.__new__(MainWindow)
    window._compact_layout_active = True
    window._presentation_coordinator = type(
        "Coordinator",
        (),
        {
            "state": PresentationState(
                resolved=ResolvedPresentation.COMPACT,
                workspace=Workspace.PREPARATION,
            )
        },
    )()
    applications: list[tuple[Workspace, bool]] = []
    window._show_compact_layout = lambda workspace, schedule_reassertion: applications.append(
        (workspace, schedule_reassertion)
    )

    MainWindow._ensure_compact_layout_exclusive(window)

    assert applications == [(Workspace.PREPARATION, False)]


def test_diagnostic_disclosure_label_matches_expanded_state() -> None:
    assert _diagnostic_toggle_text(False) == "Diagnose und Analyse anzeigen ▼"
    assert _diagnostic_toggle_text(True) == "Diagnose und Analyse ausblenden ▲"


def test_automatic_help_explains_safe_queue_and_playback_controls() -> None:
    text = _automatic_help_text()

    for expected in (
        "Ersetzen",
        "Anhängen",
        "Vollständig abspielen",
        "ersten wartenden Titel",
        "Deck-Pause",
        "Crossfader",
        "Cue-Fallback",
    ):
        assert expected in text


def test_optionmenu_policy_skips_identical_state() -> None:
    state = (("A", "B"), "A")

    assert _optionmenu_changes(state, ["A", "B"], "A") == (False, False)
    assert _optionmenu_changes(state, ["A", "B"], "B") == (False, True)
    assert _optionmenu_changes(state, ["A", "C"], "A") == (True, False)


def test_queue_pool_tracks_height_but_never_exceeds_virtualization_limits() -> None:
    assert _queue_pool_size(1) == 10
    assert _queue_pool_size(400) == 14
    assert _queue_pool_size(5000) == 20
    assert _queue_model_count(10, 20) == 20
    assert _queue_model_count(20, 10) == 20


@pytest.mark.parametrize(
    ("available_height", "kwargs", "expected"),
    (
        (0, {}, 10),
        (-100, {}, 10),
        (239, {}, 10),
        (240, {}, 10),
        (639, {}, 19),
        (640, {}, 20),
        (5000, {}, 20),
        (100, {"row_height": 25, "minimum": 2, "overscan": 3, "maximum": 9}, 7),
        (5, {"row_height": 0}, 10),
        (5, {"row_height": -2}, 10),
        (400, {"overscan": -20}, 10),
        (400, {"minimum": 30, "maximum": 20}, 20),
        (0, {"minimum": -10, "overscan": -5, "maximum": -2}, -4),
        (10**100, {"row_height": 1, "minimum": 0, "overscan": 0, "maximum": 10**99}, 10**99),
    ),
)
def test_queue_pool_size_characterizes_existing_formula(
    available_height: int, kwargs: dict[str, int], expected: int
) -> None:
    assert _queue_pool_size(available_height, **kwargs) == expected


def test_queue_pool_size_signature_remains_stable() -> None:
    assert inspect.signature(_queue_pool_size) == inspect.Signature(
        parameters=(
            inspect.Parameter(
                "available_height", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int
            ),
            inspect.Parameter(
                "row_height", inspect.Parameter.KEYWORD_ONLY, default=40, annotation=int
            ),
            inspect.Parameter(
                "minimum", inspect.Parameter.KEYWORD_ONLY, default=10, annotation=int
            ),
            inspect.Parameter(
                "overscan", inspect.Parameter.KEYWORD_ONLY, default=4, annotation=int
            ),
            inspect.Parameter(
                "maximum", inspect.Parameter.KEYWORD_ONLY, default=20, annotation=int
            ),
        ),
        return_annotation=int,
    )


@pytest.mark.parametrize(
    ("pool_target", "existing_rows", "expected"),
    (
        (10, 10, 10),
        (0, 0, 0),
        (10, -5, 10),
        (-5, 10, 10),
        (-5, -10, -5),
        (10**100, 10**99, 10**100),
    ),
)
def test_queue_model_count_characterizes_existing_formula(
    pool_target: int, existing_rows: int, expected: int
) -> None:
    assert _queue_model_count(pool_target, existing_rows) == expected


def test_queue_model_count_signature_remains_stable() -> None:
    assert inspect.signature(_queue_model_count) == inspect.Signature(
        parameters=(
            inspect.Parameter(
                "pool_target", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int
            ),
            inspect.Parameter(
                "existing_rows", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=int
            ),
        ),
        return_annotation=int,
    )


class TestVirtualizedRowPolicyExtractionContract:
    @staticmethod
    def _target_module() -> object:
        return importlib.import_module("party_player.ui.virtualized_row_policy")

    def test_target_module_exports_all_virtualized_row_policies(self) -> None:
        target_module = self._target_module()

        assert all(
            callable(getattr(target_module, name)) for name in VIRTUALIZED_ROW_POLICY_FUNCTION_NAMES
        )

    def test_main_window_keeps_exporting_all_virtualized_row_policies(self) -> None:
        imported_main_window = importlib.import_module("party_player.ui.main_window")

        assert all(
            callable(getattr(imported_main_window, name))
            for name in VIRTUALIZED_ROW_POLICY_FUNCTION_NAMES
        )

    def test_both_import_paths_export_identical_function_objects(self) -> None:
        target_module = self._target_module()

        for name in VIRTUALIZED_ROW_POLICY_FUNCTION_NAMES:
            assert getattr(main_window_module, name) is getattr(target_module, name)


def test_workspace_split_keeps_both_lists_visible_and_persists_choice() -> None:
    window = object.__new__(MainWindow)
    center = GridDouble()
    controller = SplitControllerDouble()
    window._center_panel = center
    window._controller = controller

    window._set_workspace_split(0.8)

    assert center.rows[2] == {
        "weight": 80,
        "minsize": 80,
        "uniform": "list_workspace",
    }
    assert center.rows[9] == {
        "weight": 20,
        "minsize": 80,
        "uniform": "list_workspace",
    }
    assert controller.saved == [0.8]

    window._set_workspace_split(1.0, persist=False)
    assert window._workspace_catalog_ratio == 0.8
    assert controller.saved == [0.8]


def test_workspace_focus_moves_to_live_action_or_preparation_search() -> None:
    window = object.__new__(MainWindow)
    live = FocusDouble()
    search = FocusDouble()
    window._automatic_queue_button = live
    window._search = search

    window._focus_workspace(Workspace.LIVE)
    assert live.focus_count == 1
    assert search.focus_count == 0

    window._focus_workspace(Workspace.PREPARATION)
    assert live.focus_count == 1
    assert search.focus_count == 1


def test_compact_deck_projects_existing_deck_state_without_mutation() -> None:
    track = Track(7, r"D:\Musik\long-title.mp3", "Long title", "Artist", "Album", 240.0, bpm=126.0)
    deck = Deck(
        "A",
        loaded_track=track,
        state=DeckState.PLAYING,
        volume=0.72,
        position=45.0,
        duration=240.0,
        is_on_air=True,
        cue_warning="Cue prüfen",
    )

    model = compact_deck_presentation(deck)

    assert model.title == "Artist – Long title"
    assert model.source == "long-title.mp3"
    assert model.state == "● ON AIR"
    assert model.progress == 45.0 / 240.0
    assert model.warning == "Cue prüfen"
    assert model.bpm == 126.0
    assert deck.position == 45.0


def test_repeated_compact_layout_decision_does_not_rebuild_or_reapply() -> None:
    window = object.__new__(MainWindow)
    window._presentation_layout_signature = None
    window._compact_layout_apply_count = 0
    applied: list[Workspace] = []
    window._show_compact_layout = applied.append
    window._show_large_layout = lambda: None
    state = PresentationState(resolved=ResolvedPresentation.COMPACT, workspace=Workspace.LIVE)

    window._apply_presentation_layout(state)
    window._apply_presentation_layout(state)

    assert applied == [Workspace.LIVE]
    assert window._compact_layout_apply_count == 1


def test_queue_dispose_counts_destroyed_widgets_once() -> None:
    window = object.__new__(MainWindow)
    rows = (Disposable(), Disposable())
    window._scheduled_after_ids = set()
    window._static_tooltips = []
    window.deck_a = Disposable()
    window.deck_b = Disposable()
    window._catalog_rows = []
    window._queue_rows = list(rows)
    window._queue_tooltip_manager = Closable()
    window._cover_images = {}
    window._queue_lifecycle_counters = {"destroyed_widget_count": 0}
    window._render_counters = {"widgets_destroyed_total": 0}

    window._dispose_resources()
    window._dispose_resources()

    assert [row.dispose_count for row in rows] == [1, 1]
    assert window._queue_lifecycle_counters["destroyed_widget_count"] == 12
    assert window._render_counters["widgets_destroyed_total"] == 12


def test_empty_queue_pool_placeholder_does_not_wait_for_widget_creation() -> None:
    window = object.__new__(MainWindow)
    window._queue_rows = [object(), object()]
    window._queue_view_models = [object(), object(), None, None]

    assert not window._queue_row_requires_creation(2)
    assert not window._queue_row_requires_creation(3)

    window._queue_view_models[2] = object()
    assert window._queue_row_requires_creation(2)
