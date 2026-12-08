# Private-to-public synchronization

The private production checkout and the GitHub public repository have different purposes and unrelated release history. Public updates are curated file exports, not mirrors of private commits.

## Hard rules

- Never publish the private Git history or force-push public history.
- Never export `.env`, `.secrets`, `data/`, `reports/`, logs, databases, broker exports, account data, holdings, transactions, device identifiers, or private network addresses.
- Use the exact path allowlist in `public-sync-allowlist.txt`; adding a path requires review.
- Do not copy an entire private directory merely because it contains mostly public code.
- A clean scan is necessary but does not replace human review of the complete diff.

## Export to a new staging directory

Run from the public checkout:

```bash
python scripts/export_public_snapshot.py \
  --source /path/to/private/foundf \
  --output /path/to/new/public-staging
```

The exporter:

1. accepts only tracked source files listed exactly in the allowlist;
2. refuses symlinks, forbidden paths/suffixes, private-address patterns, and oversized files;
3. writes to a new or empty directory and never overwrites an existing checkout;
4. records copied-file count and a content hash;
5. skips public-only files absent from the private source and lists them by public path;
6. never commits, pushes, or copies `.git`.

The path placeholder is intentional. Use a local path appropriate to the operator’s machine; do not paste private absolute paths into Issues or commits.

## Review and apply

Review each staged file against the public branch, manually apply only intended changes, then run:

```bash
python scripts/check_public_snapshot.py
python scripts/verify_public_export.py --root .
gitleaks git --redact=100 .
python -m pytest -q
python -m foundf_demo run
python -m foundf_demo health
git diff --check
git diff
```

`check_public_snapshot.py` enforces content/path policy and rejects unexpected binary files. `verify_public_export.py` additionally requires release files, rejects candidates outside the allowlist, and records source hashes. The generated report excludes its own changing content from that hash map; `release_provenance.py` records the final report's external hash. Neither report is a signature or a release approval.

Inspect the actual complete diff, including documentation and binary provenance. Only a reviewed normal commit and pull request may update the public branch. Production databases and services are not part of this workflow.
