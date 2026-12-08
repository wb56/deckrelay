# DeckRelay Copilot Instructions

[AGENTS.md](../AGENTS.md) is the shared project rule source.
[CONTRIBUTING.md](../CONTRIBUTING.md) defines the contribution, testing, and PR
evidence workflow. Follow their requirements; do not duplicate those standards
here.

- Codex implements and verifies changes. Use Copilot only as needed for read-only
  analysis or review in Ask mode; report findings without implementing changes.
- Do not commit, push, create or publish pull requests, or merge unless the user
  explicitly authorizes that specific operation. Authorization to implement or test is
  not authorization for Git or GitHub changes.
- Do not edit on `main`; establish a focused feature branch first.

The Git and pull-request section in `AGENTS.md` describes Codex's existing B3 workflow
and does not grant Copilot those Git permissions.

## Repository map

Paths below are relative to `src/party_player/` unless stated otherwise.

- `__main__.py` is the entry point; `app.py` initializes and wires the application.
- `ui/` contains widgets; `controllers/` coordinates user actions. Domain behavior
  lives in `services/` and feature modules/packages, including `analysis/` and `core/`.
- `repositories/` contains persistence access; `database/` contains database support
  and migrations.
- `audio/base.py` defines the backend contract, `audio/factory.py` constructs backends,
  and `audio/fake_backend.py` supports tests without real audio hardware.
- Repository-root `tests/conftest.py` provides `temporary_database` and a guard against
  opening the development database during tests.

## Development commands

Run PowerShell commands from the repository root using the project `.venv`.
For a targeted test run:

```powershell
.\scripts\Invoke-DevTests.ps1 quick -Tests tests/test_queue_controller.py
```

The runner also accepts pytest node IDs and `-Keyword`. Available regression groups
are listed in [scripts/test-groups.psd1](../scripts/test-groups.psd1).
See [CONTRIBUTING.md](../CONTRIBUTING.md) for regression/full profiles, static-check
commands, and contribution workflow; [AGENTS.md](../AGENTS.md) defines test selection
and required checks.

For GUI changes, consult the [GUI guidelines](../docs/development/gui-guidelines.md).
For dependencies, consult the
[dependency and license policy](../docs/development/dependency-license-policy.md).
