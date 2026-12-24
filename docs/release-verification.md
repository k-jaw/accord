# Verification for v0.2.0

The application checks below were rerun from a clean `git archive` of tag
`v0.2.0`, commit `bf863a8985afe5c7206b2b3e1116fb5231bc3c08`. The interpreter was
Python 3.13.13, using the existing installed environment. Exact dependency versions
and outcomes are recorded in [verification-v0.2.0.json](verification-v0.2.0.json).
This did not perform a fresh dependency installation or Docker build.

| Check | Result and scope |
| --- | --- |
| Application suite | 40 passed, using `python -m pytest -q -p no:cacheprovider`; OCI responses mocked |
| Documented HTTP smoke script | Passed against Uvicorn on `127.0.0.1:8000`; four synthetic scenarios and JSON exports |
| Protected routes | Local HTTP server with demo provider: missing/wrong credentials returned 401; correct credentials returned 200; `/healthz` remained public |
| OCI startup without a secret | Rejected before OCI initialization with `WORKBENCH_REQUIRE_AUTH=0` and with `1` |
| HTTPS load-balancer deployment | Instructions provided; not provisioned or verified |
| Deployed OCI authentication | Not verified against a running OCI instance |
| Live OCI contract review | Not verified against this tag; no release-specific live-model result is claimed |

The application sources are unchanged by the publication corrections and notebook
added after v0.2.0. The tag remains immutable. The notebook's default code cells
were executed sequentially with the same Python environment, without a Jupyter
kernel; their assertions passed. Its optional live OCI cell was skipped.

## Validation failures

`run_review` permits two attempts per specialist. The first failure supplies
validation feedback to a second full domain pass. This includes rerunning the
domain's batches, rather than retrying only the failed batch. A second failure
returns an empty finding list for that specialist, unresolved entries for its
policy requirements, and execution errors. Other specialists' validated results
remain available. The report has `review_status: partial` when some domains fail,
or `failed` when all fail. Either case has disposition `Review incomplete`. HTTP
201 means the record was saved, not that the review completed successfully.

## Conflicts across batches

Each model request receives up to eight contract chunks. There is no accumulated
cross-batch clause memory or second semantic whole-document review in v0.2.0.
After validation, the arbitrator:

1. Aggregates and deduplicates findings from all batches and specialists.
2. Preserves differing edits proposed by different domains to overlapping text
   offsets. This detects an editing conflict, not all contradictory clauses.
3. Scans the complete extracted text for distinct `Net N` payment periods, but
   creates a payment conflict only when a validated `FIN-01` finding is present.
   Thus this narrow check can span batches, but it can miss a conflict if the
   model returns no `FIN-01` finding or uses unrecognized payment phrasing.

Distant semantic contradictions and contractual precedence require human review.
A general cross-batch contradiction detector is not implemented. The notebook
shows both the conditional payment check and the no-finding limitation without
making a model-accuracy claim.

## Publication hosting

The notebook is [notebooks/accord-contract-review.ipynb](../notebooks/accord-contract-review.ipynb).
It and the source must be hosted by Oracle or Oracle DevRel before the blog can
meet the reviewer's hosting requirement. A personal GitHub copy does not satisfy
that requirement. Organization publication depends on maintainer access; do not
substitute an uncreated Oracle URL in the blog.
