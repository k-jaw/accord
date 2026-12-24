# Accord: Contract risk and compliance review

Compare vendor MSAs and SOWs with a versioned company policy. Accord runs Legal,
Procurement, and Security specialist assessments, validates source quotations,
and presents findings, proposed wording, open questions, and review history in a
browser workbench. A human reviewer decides what to accept.

This is a single-workspace prototype with synthetic contracts and a fictional
policy. It does not approve contracts, authenticate supplier evidence, or establish
GDPR compliance or SOC 2 assurance.

- [Blog walkthrough](docs/building-contract-review-with-oci-generative-ai.md)
- [OCI deployment, IAM, and authentication](docs/oci-deployment.md)
- [Technical notebook](notebooks/accord-contract-review.ipynb)
- [HTTPS setup](docs/https-setup.md)
- [Release verification](docs/release-verification.md)
- [Source repository](https://github.com/k-jaw/accord)

## Run locally

Use Python 3.11 or later. From the project root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
REVIEW_MODE=demo WORKBENCH_ACCESS_TOKEN='' WORKBENCH_REQUIRE_AUTH=0 \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [the local workbench](http://127.0.0.1:8000). Authentication is disabled only
for this loopback-bound synthetic demo. Run the bundled clean, indemnification-cap,
payment-conflict, and privacy-gap SOWs. Inspect Findings, Executive brief, Activity,
and History; export a JSON review record.

In another terminal:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke.py
```

The smoke script expects the unauthenticated demo on port 8000. Automated OCI
checks use mocked responses; they do not measure live-model accuracy.

## Architecture and modes

FastAPI serves the interface and API. Python runs three specialist tasks in
parallel, then validates, deduplicates, and aggregates the results. SQLite stores
extracted documents, review records, and local retrieval vectors.

| Specialist | Internal domain | Sample policy |
| --- | --- | --- |
| Legal | `legal` | Indemnification, governing law, and ownership/licensing |
| Procurement | `financial` | Payment periods, rate caps, and milestone acceptance |
| Security | `security` | Data-processing boundaries and supplier assurance |

The Procurement label describes the role; `financial` and `FIN-*` remain the
internal domain and policy identifiers in code and exported reports.

- **Demo mode:** deterministic pattern checks for the supplied fixtures. Uploaded
  contracts remain subject to manual review. Supporting files are recorded but
  are not semantically assessed in this mode.
- **OCI mode:** separate model requests for each domain, with one bounded repair
  attempt after invalid output. All specialists use the same configured model.
  This calls OCI Generative AI inference directly, without the managed OCI
  Generative AI Agents service.

Edit `data/policy.json` to supply approved requirements, increment its version,
and restart the application. Changing that file does not implement new demo
pattern checks. Source PDFs/DOCX files are parsed but their original binaries are
not retained in SQLite; retain originals separately when needed.

## Authentication and OCI deployment

See the [deployment guide](docs/oci-deployment.md) for image publication, dynamic
group and policy statements, network access, and verification. The OCI settings
explicitly include:

```text
REVIEW_MODE=oci
WORKBENCH_REQUIRE_AUTH=1
WORKBENCH_ACCESS_TOKEN=<generated secret of at least 24 characters>
OCI_AUTH_TYPE=RESOURCE_PRINCIPAL
OCI_COMPARTMENT_ID=<target GenAI compartment OCID>
OCI_GENAI_ENDPOINT=https://inference.generativeai.us-chicago-1.oci.oraclecloud.com
OCI_CHAT_MODEL_ID=cohere.command-a-03-2025
OCI_CHAT_FORMAT=COHERE
```

Use a model available in your region and tenancy. Browser/API login is HTTP Basic
with username `accord` and the workbench secret as password. Use HTTPS for remote
access. Every route except `/healthz` is protected when a secret is set. OCI mode
independently rejects a secret shorter than 24 characters; the Docker image also
sets `WORKBENCH_REQUIRE_AUTH=1`, including for demo mode. Resource-principal
credentials authorize OCI calls and are separate from workbench login.

`.env.example` lists additional settings. It is a reference file, not an active
configuration. The app loads `.env` when present; do not commit that file. API-key
authentication (`OCI_AUTH_TYPE=API_KEY`) uses a local OCI SDK configuration and is
an alternative for local OCI testing. Do not fabricate resource-principal
credential variables on a laptop.

## Supporting evidence and prompt injection

Upload evidence, select it on the contract, and run another review. The new report
records its IDs and digests; earlier reviews remain available. Supporting files,
contracts, and reference examples are untrusted data. They cannot replace the
application's corporate policy. Model messages separate these data fields from
system instructions and tell specialists to follow only the supplied policy.

Output validation checks structure, permitted policy IDs, domain, and exact
contract quotations. Severity is taken from policy. These checks do not prove
that a model interpreted policy correctly or resisted an injected instruction.
Reviewers must verify evidence authenticity, applicability, and the reasoning
behind proposed changes. The agents have no tools to approve contracts or modify
policy. See the [blog's threat-model discussion](docs/building-contract-review-with-oci-generative-ai.md#treat-documents-as-potential-prompt-injection-sources)
for implemented controls and evaluation limits.

## Optional datasets and integrations

The default demo needs no external dataset, embedding model, or Oracle database.
Use CUAD and SEC exhibits as extraction/reference examples, not company policy or
compliance ground truth.

Download the official CUAD SQuAD JSON separately, then import a small subset:

```sh
.venv/bin/python -m scripts.import_public --cuad /path/to/CUAD_v1.json --limit 10
```

Attribution: *CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review*,
Hendrycks, Burns, Chen, and Ball (2021), The Atticus Project. Dataset: CC BY 4.0.
See the [official CUAD repository](https://github.com/The-Atticus-Project/cuad).
The importer records provenance, original answer offsets, and a download digest.
Public datasets and runtime records are excluded from this repository.

The SEC importer accepts a direct exhibit URL and requires an identifying
`SEC_USER_AGENT`; see `python -m scripts.import_public --help` and
[SEC developer guidance](https://www.sec.gov/about/developer-resources).

Optional integrations:

- **Object Storage:** explicitly fetch an object using configured namespace/bucket
  and object-read IAM access. This does not automatically archive uploads.
- **OCI embeddings:** set `OCI_EMBED_MODEL_ID` and explicitly build the index.
  Without this setting, retrieval uses local lexical vectors.
- **Oracle AI Vector Search:** apply `sql/schema.sql` and set the Oracle connection
  variables. This replaces vector retrieval only; review/document records stay
  in SQLite.

## API and limits

API schemas are at `/docs`. Main endpoints are `/api/documents`, `/api/reviews`,
`/api/search`, `/api/policy`, `/api/status`, and `/healthz`. A review returning HTTP
201 may still be `partial` or `failed`; inspect `review_status`, `execution_errors`,
and Activity. A configured “OCI connected” label is not proof of a model call.

Uploads are limited to 20 MB, 300 PDF pages, and 500,000 extracted characters.
Scanned PDFs need upstream OCR. A review accepts up to ten supporting files,
totaling 30,000 characters. Proposed wording is separate from the source text.

The prototype has a shared secret, one workspace, and synchronous reviews with
one admitted review per process. It does not supply SSO, reviewer roles, approval
routing, durable job queues, or an immutable audit ledger. OCI container-local
storage is ephemeral; use durable storage and verify backup/restore before
business use. Do not scale replicas against a shared SQLite file.

## Project files

```text
app/                   API, specialists, parser, storage, and browser interface
data/policy.json       Fictional versioned procurement policy
data/synthetic/        One policy document and four synthetic SOWs
scripts/               Dataset import, sample generation, and HTTP smoke check
sql/schema.sql         Optional Oracle vector schema
tests/                 Application tests and mocked OCI checks
docs/                  Blog, deployment guide, and architecture figure
dockerfile             Protected container image definition
.env.example           Configuration reference without credentials
```
