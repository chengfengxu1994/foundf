# Release process

FoundF uses [Semantic Versioning](https://semver.org/). The initial public line is expected to be `0.1.x`: the demo is useful, but public contracts and provider coverage are not mature enough for `1.0.0`.

No release is created by automation without maintainer approval. The first candidate is `v0.1.0-alpha.1` (Python package version `0.1.0a1`); it is not a published tag until separately approved. A stable `v0.1.0` requires the same gates plus an explicit maturity review.

## Pre-release gates

1. Confirm the maintainer has approved the source license and that all included third-party material is compatible.
2. Merge reviewed changes through a pull request; never force-push or rewrite public history.
3. Confirm `CHANGELOG.md`, `ROADMAP.md`, README, and `CITATION.cff` match the actual candidate.
4. Run the full CI and Security workflows on the exact merge commit. All required jobs must pass.
5. Run a fresh clone on Linux and Windows and complete the no-key demo.
6. Build all Docker entry points and complete the container HTTP smoke test.
7. Run Gitleaks on full public history, the public-file policy checker, and pip-audit. Investigate rather than suppress findings.
8. Verify no new `data/`, `reports/`, credentials, private paths, device identifiers, account information, or unreviewed images were added.

## Version and tag

For version `X.Y.Z`:

- update the application version, changelog, and citation metadata as applicable;
- use `X.Y.Z` in package/API version fields and tag `vX.Y.Z`;
- increment MAJOR for incompatible public-contract changes, MINOR for backward-compatible capabilities, and PATCH for backward-compatible fixes;
- during `0.x`, document any contract change explicitly even when technically permitted by SemVer.

Create an annotated tag only after maintainer approval:

```bash
git tag -a vX.Y.Z <reviewed-merge-commit> -m "FoundF vX.Y.Z"
git push origin vX.Y.Z
```

Create the GitHub Release from that exact tag, attach only reproducible public evidence, and link the changelog. Do not attach databases, private reports, screenshots of real accounts, or generated credentials.

## Post-release

- Verify the tag’s archive in a clean environment.
- Open an Issue for any known regression or deferred blocker.
- Move completed roadmap items without overstating maturity.
- If a release is unsafe, document and yank/delist it where supported; do not rewrite the public tag to hide it.
