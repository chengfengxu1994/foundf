# Persistent maintenance

Maintenance automation produces evidence, not automatic changes. Scheduled jobs never modify a production database, real strategy, account configuration, or private environment.

## Daily — lightweight regression

The `Maintenance` workflow runs at 04:23 UTC:

- unit tests (`pytest -m "not integration"`);
- synthetic demo initialization and read-only health check.

A failure is reviewed on the next maintainer workday. No issue or commit is created merely because a scheduled job ran.

## Weekly — full validation

The Monday 05:37 UTC job runs:

- the full test suite and repository-wide coverage;
- OSV audits for full runtime and Dashboard dependencies;
- a coverage artifact retained by GitHub Actions.

The maintainer reviews open Issues and dependency alerts, prioritizing security and data correctness over feature count. Existing duplicate or superseded work is closed with a factual reason rather than artificial activity.

## Monthly — release and roadmap review

On the third day of each month at 06:53 UTC, the workflow writes a job summary of milestones and open Issues. It does not change the roadmap or create a commit.

At each monthly review, maintainers should:

1. evaluate the next version against `docs/RELEASING.md` rather than elapsed time;
2. update `ROADMAP.md` only when priorities or verified facts changed;
3. close or rescope technical debt with acceptance evidence;
4. review the no-key demo, supported platforms, license notices, and security report queue;
5. record unresolved blockers in an existing Issue instead of generating placeholder work.

## Manual operation

Any job can also be started with `workflow_dispatch`. The job conditions run all applicable maintenance checks during a manual run.

Local equivalents are documented in `docs/DEVELOPMENT.md` and `CONTRIBUTING.md`. Use `gh run list --workflow maintenance.yml` and `gh run view <run-id>` to inspect actual results. Scheduled success is not evidence of a release approval.
