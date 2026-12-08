# Security policy

## Scope

This public repository contains research software, provider adapters, and simulated-account tooling. It must not contain real broker login, live-order automation, production account data, or private credentials.

Security-sensitive areas include:

- credential and secret handling;
- provider responses and parsers;
- DuckDB writes, migrations, and file paths;
- point-in-time/data-leakage boundaries;
- API authentication and read-only projections;
- Docker permissions and mounted data;
- phone/simulation adapters and device selection;
- private-to-public export allowlists.

## Report a vulnerability privately

Use **GitHub private vulnerability reporting**:

<https://github.com/chengfengxu1994/foundf/security/advisories/new>

If private reporting is unavailable, contact the maintainer through the private contact options on <https://github.com/chengfengxu1994>. Do not open a public Issue containing exploit details, credentials, account information, holdings, transactions, device identifiers, private addresses, or production logs.

Please include:

1. affected commit and file/function;
2. impact and realistic preconditions;
3. a minimal reproduction using synthetic data;
4. any proposed mitigation;
5. whether the issue may already have exposed data.

The maintainer aims to acknowledge a complete report within 7 days and provide a remediation or coordination plan within 30 days. These are goals, not a service-level guarantee. Public disclosure should be coordinated after a fix or risk reduction is available.

## Safe reproduction

- Use only code and systems you own or are explicitly authorized to test.
- Use synthetic fixtures, temporary directories, and the no-key demo.
- Never test against a real brokerage account or another person’s service.
- Do not include a real token in a report. If a credential was exposed, revoke it through its provider first and report only its type and location.
- Do not access, copy, or retain private production data to demonstrate an issue.

## Security defaults

- External collection and automation are disabled by default.
- Demo data is synthetic and stored separately from the default warehouse.
- Dashboard host binding defaults to loopback; use authentication and HTTPS before any network exposure.
- Forwarded client headers are accepted only from explicit `FOUNDF_TRUSTED_PROXY_HOSTS` IP/CIDR entries, defaulting to loopback. Compose passes the same list to Uvicorn as `FORWARDED_ALLOW_IPS`. Wildcards are not supported.
- Missing or invalid inputs fail closed rather than becoming default values.
- CI includes Gitleaks, public-content policy checks, dependency review, and pip-audit using OSV. No scanner proves the absence of every vulnerability.

## Supported versions

There is no formal public Release yet. Security fixes are evaluated on the public `main` branch. Once releases begin, this page will list supported versions and backport policy.

## Legal and data-source obligations

Provider credentials and datasets remain subject to their owners’ terms. FoundF does not grant rights to third-party data. A license to use source code is not a license to redistribute market data or broker records.
