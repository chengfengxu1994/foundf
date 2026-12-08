# Contributing to FoundF

Thank you for improving the reliability and reproducibility of investment research. Contributions are accepted as ordinary pull requests; no account data, trading authorization, or access to the maintainer’s production system is needed.

## Start here

1. Read [README.md](README.md), [docs/PROJECT_VISION.md](docs/PROJECT_VISION.md), and [AGENTS.md](AGENTS.md).
2. Check existing Issues and pull requests before starting substantial work.
3. Open an Issue for a design change, new data source, schema migration, or strategy behavior change. A small bug fix or documentation correction can go directly to a PR.
4. Fork the public repository and create a focused branch from `main`. Do not copy private operational history into your branch.

## Development setup

Linux/macOS:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
```

Python 3.10+ is supported. CI covers Python 3.10 and 3.12 on Linux and Python 3.12 on Windows. Report the exact interpreter, OS, dependency versions, command, and failure output when proposing a compatibility fix.

## Change boundaries

- Prefer the authoritative module listed in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md); do not add another parallel backtest or factor implementation without an approved design.
- Preserve point-in-time boundaries, source timestamps, non-zero costs, benchmark identity, and failure reasons.
- Missing, stale, non-finite, ambiguous, mixed-currency, or unreconciled inputs must fail closed. Never replace them with guessed values or zeros to obtain a passing result.
- New factors need a definition, input provenance, correctness tests, out-of-sample evaluation, and stability evidence. Historical return alone is not acceptance evidence.
- Research output never becomes a production strategy change automatically.
- Keep the demo deterministic, offline, key-free, and isolated in `data/demo`.
- Do not enable real broker login, account capture, or order automation in the public repository.
- Do not commit `.env`, credentials, account data, holdings, fills, runtime databases, logs, device identifiers, private addresses, UI captures, or private reports.
- The only screenshot exception is a reviewed synthetic demo image under `docs/assets/`; it must contain no personal or external private data.

## Tests and checks

Add or update tests for every behavior change. Tests must exercise real calculations with isolated temporary files; do not mock the calculation being tested or weaken assertions to make a defect pass.

```bash
ruff check .
mypy foundf
python scripts/audit_repository.py --root . --fail-on-cycles
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python scripts/check_public_snapshot.py
python -m pip check
pip-audit --vulnerability-service osv -r requirements.txt
docker compose config --quiet
docker compose -f docker-compose.yml -f compose.demo.yaml config --quiet
git diff --check
```

For dashboard changes, also run:

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
# In another shell, with the demo already initialized:
FOUNDF_SMOKE_URL=http://127.0.0.1:8000 python scripts/smoke_demo.py
```

For changes affecting multiple platforms, say exactly which OS/Python combinations were executed. “Not run” is acceptable evidence; an unverified claim is not.

## Pull request checklist

- Explain the user or maintenance problem and the measured change.
- List modified contracts, commands run, test counts, and remaining limitations.
- Keep unrelated formatting, strategy edits, and generated artifacts out of the PR.
- Update documentation and comments that describe old behavior.
- Include no performance or return claim unless the input, methodology, and reproducible evidence are included and clearly labeled.
- Ensure CI and Security workflows pass. The maintainers may request additional reproduction evidence.

By submitting a contribution, you confirm that you have the right to submit it and agree that it may be distributed under the project’s Apache-2.0 license, without additional terms. Preserve existing attribution notices and disclose any third-party material and its license in the pull request.
