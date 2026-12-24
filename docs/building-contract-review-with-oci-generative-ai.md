# Building a multi-agent contract review application on OCI

*Three specialist agents, source-linked findings, and a browser workbench powered by OCI Generative AI*

Reviewing a supplier agreement involves several perspectives: Legal checks obligations, Procurement examines commercial terms, and Security reviews data-processing and assurance requirements. Each team needs findings tied to the contract and the company’s policy.

We built **Accord**, a multi-agent contract review prototype, to bring those assessments into one workflow. A reviewer uploads a Master Services Agreement (MSA) or Statement of Work (SOW), runs three specialist agents, and receives findings, proposed wording, open questions, and an exportable review record.

The demonstration uses synthetic contracts and a fictional procurement policy. It supports human review and does not approve or sign contracts.

## Key takeaways

- Coordinate Legal, Procurement, and Security agents in parallel, with application-controlled validation and aggregation.
- Package the application in **OCI Container Registry**, run it on **OCI Container Instances**, and use **OCI Generative AI** for model inference.
- Preserve source quotations, policy references, supporting evidence, and review history so a person can inspect each assessment.

## OCI services used

| OCI product | Role in the implementation |
| --- | --- |
| **OCI Container Registry (OCIR)** | Stores tagged Docker images that are pushed by the developer and pulled by the container instance. |
| **OCI Container Instances** | Runs the FastAPI application, browser workbench, and Python agent orchestrator in one container. |
| **OCI Generative AI** | Provides Cohere Command A inference for the three specialist agents. |
| **OCI Identity and Access Management (IAM)** | Authorizes the container’s resource principal through dynamic groups and policies. |
| **OCI Virtual Cloud Network (VCN)** | Provides the subnet, routing, public IP access, and restricted security-list ingress for the test environment. |

The deployment separates image storage, application execution, and model inference. [OCIR](https://docs.oracle.com/en-us/iaas/Content/Registry/Concepts/registryoverview.htm) holds the image, [Container Instances](https://docs.oracle.com/en-us/iaas/Content/container-instances/overview-of-container-instances.htm) runs it, and [Generative AI](https://docs.oracle.com/en-us/iaas/Content/generative-ai/overview.htm) answers the model requests.

Optional adapters support **OCI Object Storage**, **OCI Generative AI embeddings**, and **Oracle Database AI Vector Search**. These were not required for the demonstrated review. The earlier synthetic test used direct container access. The deployment instructions below add an HTTPS load balancer before remote workbench login.

## A bounded multi-agent architecture

![Accord multi-agent architecture: OCIR supplies the application image to Container Instances; FastAPI coordinates three specialist agents that call OCI Generative AI; IAM controls service access; validation and arbitration produce saved reviews.](assets/accord-architecture.png)

*Figure 1. Three specialist agents share one configured model. Python coordinates their work; validation and arbitration are deterministic application components.*

Each agent receives the contract, its domain-specific policy rules, and selected supporting documents. It makes separate model requests and returns structured findings and unresolved questions.

| Agent | Responsibilities |
| --- | --- |
| **Legal agent** | Indemnification, governing law, and ownership/licensing of deliverables. |
| **Procurement agent** | Invoice terms, services rates, and milestone allocations and acceptance. |
| **Security agent** | Personal-data processing boundaries and supplier assurance requirements. |

The Procurement agent uses the internal domain identifier `financial` and `FIN-*` policy IDs; the Security agent also covers privacy. These identifiers remain unchanged in code and exported reports.

Python runs the agents concurrently:

```python
with ThreadPoolExecutor(max_workers=3) as pool:
    pairs = list(pool.map(specialist, DOMAINS))
```

This is a **role-based multi-agent workflow**: separate tasks and request contexts, followed by aggregation. All three agents use the same configured foundation model. They do not independently modify documents or conduct an open-ended debate.

The orchestration lives in our application. OCI Generative AI supplies inference; the implementation does not use the managed OCI Generative AI Agents service.

## From document to review record

FastAPI serves the browser and API, while Uvicorn runs the application server. SQLite stores extracted documents, review records, and local retrieval vectors.

The review follows five stages:

1. **Extract and chunk.** Parse PDF, DOCX, Markdown, or UTF-8 text into overlapping chunks with source IDs and offsets into the extracted text.
2. **Apply policy.** Supply the relevant rules from `data/policy.json`. Each rule has an ID, domain, severity, requirement, and example replacement wording. Every report retains the policy snapshot and version.
3. **Run the agents.** Send contract batches and domain policies to OCI Generative AI. The deployed configuration uses `cohere.command-a-03-2025`; model ID and endpoint are configurable.
4. **Validate and aggregate.** Check output structure, domain, policy IDs, and exact source quotations. Apply severity from policy, deduplicate findings, and preserve detected conflicts for human resolution.
5. **Save and inspect.** Present findings, proposed wording, an executive brief, activity, history, and a JSON audit export.

Each agent processes batches of up to eight chunks. If output parsing or validation fails, the application retries that specialist's full batch loop once with validation feedback. If the second attempt fails, that specialist contributes no findings, its policy requirements remain unresolved, and its execution errors appear in Activity. Other specialists can still contribute validated results. The overall status is `partial` when some domains fail or `failed` when all three fail; either produces “Review incomplete.” An HTTP 201 response means the report was saved, not that all specialists succeeded.

Batches do not share accumulated clause memory. After aggregation, the arbitrator flags different specialists proposing incompatible edits to overlapping text offsets. A separate scan of the full contract flags different `Net N` payment periods, even across batches, but only when a validated `FIN-01` finding exists. It can miss a conflict when no such finding is returned, and it does not establish which provision takes precedence. General semantic contradictions across distant batches require human review. See the [release verification and limitations](release-verification.md).

### Treat documents as potential prompt-injection sources

Contracts, retrieved reference examples, and supporting documents can contain instructions that try to override policy, suppress findings, or influence a review. The application supplies them in separately named JSON fields: `untrusted_contract_chunks`, `untrusted_reference_examples`, and `untrusted_supporting_documents`. Their contents remain separate from the system instructions. The system message identifies only the application-supplied corporate policy as normative and directs agents to treat all document content as data. The authoritative rules come from the versioned `data/policy.json`; selecting an uploaded file as evidence cannot replace that policy.

Application code validates output structure, allowed domain and policy IDs, and exact contract quotations, and derives severity from policy. Agents return proposed findings; they are not given tools to execute document instructions, modify policy, or approve contracts. Reports retain the policy snapshot, selected evidence IDs and digests, and open questions for reviewer inspection.

These controls reduce exposure but do not establish prompt-injection resistance. A model can quote a real clause and cite an allowed rule while misinterpreting the policy or accepting a forged supporting document. JSON labels, schema checks, and quote validation do not authenticate evidence or prove semantic correctness. Reviewers must confirm supporting-document authenticity and applicability and inspect the rationale against the approved policy before accepting proposed edits. Adversarial evaluation remains a requirement before broader use. Test cases should include documents instructing the agent to ignore a rule or treat a forged assurance report as authoritative; the existing mocked tests verify request separation, not live-model resistance.

## Demonstrate a payment-policy review

The synthetic Meridian SOW contains two provisions:

> All accepted invoices are payable Net 45 after receipt.

> Notwithstanding the invoice terms, milestone invoices are payable Net 15 after receipt.

The sample company policy requires Procurement to resolve conflicting payment periods. Running the deterministic demo from `v0.2.0` returns:

| Result | Demo value |
| --- | --- |
| Policy finding | FIN-01: conflicting payment terms |
| Findings | 1 |
| Unresolved conflicts | 1 |
| Review limitations | 0 |
| Disposition | Changes required |

The reviewer can inspect the quotation, proposed wording, and conflict before deciding how to revise the agreement. This verifies application behavior for one synthetic fixture. A live OCI review has not been verified against this exact release, so these values are not a live-model accuracy result.

When more information is needed, the reviewer can upload supporting evidence, select it on the contract, and run another review. OCI mode supplies that content as unverified evidence. Each run gets a new review ID, preserving earlier reports in History. Proposed wording remains separate from the original contract.

## Run locally and deploy to OCI

### Get the project files

Clone the [Accord source repository](https://github.com/k-jaw/accord), including `requirements.txt`, `dockerfile`, `app/`, `data/`, `scripts/`, and `tests/`. See the [project README](../README.md) and [deployment guide](oci-deployment.md) for the accompanying files and configuration.

The application examples correspond to [release v0.2.0](https://github.com/k-jaw/accord/tree/v0.2.0), commit `bf863a8`. The HTTPS guide, notebook, and verification record were added after that release. Start with the application revision below and use the linked current guides for the publication corrections:

```sh
git clone --branch v0.2.0 https://github.com/k-jaw/accord.git
cd accord
```

### Run the local demo

Demo mode uses deterministic pattern checks without cloud requests. From the project root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
REVIEW_MODE=demo WORKBENCH_ACCESS_TOKEN='' WORKBENCH_REQUIRE_AUTH=0 \
  .venv/bin/python -m uvicorn app.main:app \
  --host 127.0.0.1 --port 8000
```

Authentication is disabled only for this loopback-bound local demo, which uses synthetic data. Open `http://127.0.0.1:8000`. In another terminal, run:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke.py
```

A clean archive of `v0.2.0` passed **40 application and regression tests**, including mocked OCI requests, and the HTTP smoke script passed all four synthetic scenarios. Local protected-server checks also verified public health, 401 responses for missing or wrong credentials, and successful authenticated access. These checks used Python 3.13.13 with an existing installed environment; a fresh dependency install, image build, deployed authentication, TLS, and release-pinned live OCI review remain unverified. See the [verification record](release-verification.md) for scope and exact results.

### Deploy the protected workbench

For an x86 container instance, build and push a tagged image to OCIR. Substitute your own namespace:

```sh
docker build --platform linux/amd64 -f dockerfile \
  -t ord.ocir.io/YOUR_NAMESPACE/accord:v0.2.0 .
docker login ord.ocir.io
docker push ord.ocir.io/YOUR_NAMESPACE/accord:v0.2.0
```

Create an OCI Container Instance using that image, leave startup overrides empty, and configure:

```text
REVIEW_MODE=oci
OCI_AUTH_TYPE=RESOURCE_PRINCIPAL
OCI_COMPARTMENT_ID=<complete target compartment OCID>
OCI_GENAI_ENDPOINT=https://inference.generativeai.us-chicago-1.oci.oraclecloud.com
OCI_CHAT_MODEL_ID=cohere.command-a-03-2025
OCI_CHAT_FORMAT=COHERE
ACRCR_DATA_DIR=/app/.runtime
WORKBENCH_REQUIRE_AUTH=1
WORKBENCH_ACCESS_TOKEN=<generated secret of at least 24 characters>
```

The deployment explicitly enables authentication with `WORKBENCH_REQUIRE_AUTH=1`. The Docker image also sets this flag. Independently, `REVIEW_MODE=oci` rejects startup if the access secret is shorter than 24 characters, even if the flag is omitted or set to `0`. With the secret configured, middleware protects every route except `/healthz` using HTTP Basic authentication: username `accord`, password `WORKBENCH_ACCESS_TOKEN`. This is application access protection; OCI resource-principal authentication separately authorizes cloud API requests.

Enable resource-principal access on the container (`isResourcePrincipalDisabled=false`). Create a dynamic group named `accord-reviewers` using the following matching rule; replace the placeholder with the **container instance's compartment OCID**:

```text
ALL {resource.type = 'computecontainerinstance', resource.compartment.id = '<CONTAINER_COMPARTMENT_OCID>'}
```

Then grant that group permission to invoke chat in the **target GenAI compartment** set in `OCI_COMPARTMENT_ID`. In this policy statement, replace the placeholder with that compartment's **name**, not its OCID:

```text
Allow dynamic-group accord-reviewers to use generative-ai-chat in compartment <GENAI_COMPARTMENT_NAME>
```

The container and GenAI compartments can differ. Create the policy at a scope that can grant access to the target compartment. For a non-default identity domain, qualify the dynamic-group name as `'DOMAIN_NAME'/'accord-reviewers'`. The SDK obtains runtime credentials without baking a local signing key into the image. See Oracle's [Container Instances dynamic-group example](https://docs.oracle.com/en/learn/container-instances-compute/index.html) and [GenAI API permissions](https://docs.oracle.com/en-us/iaas/Content/generative-ai/model-permissions.htm). Optional embedding calls need `use generative-ai-text-embedding`; optional Object Storage ingestion needs separately scoped object-read permission. Those permissions are not required for the chat-only walkthrough.

### Configure HTTPS before remote login

The application listens on HTTP port **8000** and does not configure TLS itself. Complete the [HTTPS setup guide](https-setup.md) before the verification commands below. It shows how to create an OCI Load Balancer, register the container's private IP and `/healthz` backend, restrict backend ingress, import a trusted certificate, create a port 443 HTTPS listener, and point your hostname at the load balancer. It links the corresponding Oracle Console procedures.

That guide terminates client TLS at the load balancer and forwards HTTP over the restricted private network. It does not provide TLS on the backend hop; deployments requiring encryption there need a TLS-capable backend and certificate verification. Use the certificate hostname for `ACCORD_BASE_URL`, remove direct public access to port 8000, and do not send the workbench secret over remote HTTP.

Verify access protection through your configured HTTPS address before uploading a contract:

```sh
export ACCORD_BASE_URL='https://YOUR_CONFIGURED_HOSTNAME'
# Expected: 200, public liveness only.
curl -sS -o /dev/null -w '%{http_code}\n' "$ACCORD_BASE_URL/healthz"
# Expected: 401 without credentials, including for the browser and API docs.
curl -sS -o /dev/null -w '%{http_code}\n' "$ACCORD_BASE_URL/api/status"
# Expected: 200 after entering the configured password at the prompt.
curl --fail-with-body --user accord "$ACCORD_BASE_URL/api/status"
```

Local checks establish the application behavior described above; repeat these commands to confirm it on your running deployment. Deployed authentication and TLS have not been verified for this release. Then run a contract to verify inference. The interface’s “OCI connected” label reflects configuration; a completed OCI-mode report with validated specialist output and no execution errors is the stronger application-level check.

## Prepare for broader use

The pilot uses SQLite in the container’s local filesystem. OCI documents that restarting a container instance loses ephemeral data, so production retention needs durable storage and tested recovery. [OCI storage behavior](https://docs.oracle.com/en-us/iaas/Content/container-instances/restarting-a-container-instance.htm)

The [technical notebook](../notebooks/accord-contract-review.ipynb) exercises synthetic reviews, source evidence, access protection, validation failures, and the cross-batch payment-check limitation. Its default cells make no cloud calls; live OCI verification is a separate explicit opt-in. The notebook and corrected guides are publication additions after `v0.2.0`. Oracle or Oracle DevRel hosting of both the source and notebook remains a publication requirement until the organization upload is complete.

The next steps are an approved business policy, a representative evaluation set, durable document/report storage, TLS, SSO and reviewer roles, and queued review jobs. The current application is a single-workspace prototype with synchronous reviews and a shared access secret.

## FAQ

### Is this a multi-agent application?

Yes. Three specialist agents run separate domain assessments in parallel. Application code validates and aggregates their outputs. All three use the same configured model.

### Which OCI products are required, and does this use OCI Generative AI Agents?

The demonstrated deployment uses OCI Container Registry, Container Instances, Generative AI, IAM, and VCN networking. Python implements orchestration and calls the inference API directly; the managed OCI Generative AI Agents service is not used. Object Storage, embeddings, and Oracle vector search are optional adapters. SQLite stores review records. The earlier synthetic test did not require a load balancer. The remote-access walkthrough now includes an OCI HTTPS load balancer; see the linked setup guide.

### Can it approve contracts?

No. It proposes wording and identifies issues for human review. “No detected deviations” is not approval or proof of compliance.

### Can I add evidence and review again?

Yes. Upload supporting documents, select them on the contract, and rerun. OCI mode includes their extracted contents in the assessment, and the new report records their IDs and digests. Earlier reviews remain available.

### Do the tests establish model accuracy?

No. The 40 tests verify application behavior and regressions, with OCI responses mocked. The Meridian result shown here is from the deterministic release fixture. A release-pinned live OCI result is not yet verified. Broader accuracy claims require a representative evaluation set and scoring criteria.
