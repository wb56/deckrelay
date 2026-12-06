# DeckRelay Copilot Instructions

`AGENTS.md` is the shared project rule source. `CONTRIBUTING.md` defines the
contribution, testing, and PR evidence workflow. Follow their quality, security,
architecture, documentation, and testing requirements; do not duplicate those standards
here.

- Codex implements and verifies changes. Use Copilot only as needed for read-only
  analysis or review in Ask mode; report findings without implementing changes.
- Do not commit, push, create or publish pull requests, or merge unless the user
  explicitly authorizes that specific operation. Authorization to implement or test is
  not authorization for Git or GitHub changes.
- Do not edit on `main`; establish a focused feature branch first.

The Git and pull-request section in `AGENTS.md` describes Codex's existing B3 workflow
and does not grant Copilot those Git permissions.
