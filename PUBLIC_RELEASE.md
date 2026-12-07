# Public release boundary

The initial public snapshot was assembled from a positive file allowlist and started with new Git history on 2026-09-01. It was not a mirror of private production history.

Included: application framework, example configuration, Docker/API scaffolding, investment research engines, and simulation-only adapters.

Excluded: databases and datasets, generated reports, runtime artifacts, personal project records, real-account integrations, credentials, device identifiers, private addresses, and operational handoff notes.

The current development branch adds a deterministic synthetic demo, real tests, community documentation, and CI. Synthetic source code and a reviewed synthetic Dashboard screenshot are included; generated demo databases and results remain ignored.

No formal version tag or GitHub Release exists yet. See `CHANGELOG.md`, `ROADMAP.md`, and `docs/RELEASING.md`. FoundF source code and documentation are licensed under Apache-2.0; see `LICENSE` and `NOTICE`.

Use `docs/PUBLIC_SYNC.md` and `public-sync-allowlist.txt` for subsequent private-to-public changes. Never import private Git history or force-push the public branch.
