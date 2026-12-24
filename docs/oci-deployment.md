# Deploy Accord to OCI Container Instances

Run the [local demo and tests](../README.md#run-locally) first. This guide deploys
the web workbench; it does not provision cloud resources automatically. Substitute
your own registry namespace, compartment, networking, and secret values.

## Build and push the image

Use the platform matching your container-instance shape. For an x86 instance:

```sh
docker build --platform linux/amd64 -f dockerfile \
  -t ord.ocir.io/YOUR_NAMESPACE/accord:v0.2.0 .
docker login ord.ocir.io
docker push ord.ocir.io/YOUR_NAMESPACE/accord:v0.2.0
```

Use an OCI auth token for Docker login; follow the
[OCIR push instructions](https://docs.oracle.com/en-us/iaas/Content/Registry/Tasks/registrypushingimagesusingthedockercli.htm).
The registry token, workbench password, and resource principal serve separate
purposes. Leave container command and argument overrides empty so the image starts
Uvicorn on `0.0.0.0:8000`.

## Enable the resource principal and grant IAM access

Set `isResourcePrincipalDisabled=false` on the container. OCI supplies its runtime
credentials; do not bake a local OCI key into the image.

Create a dynamic group named `accord-reviewers` matching the container instance's
compartment, substituting the complete compartment OCID:

```text
ALL {resource.type = 'computecontainerinstance', resource.compartment.id = '<CONTAINER_COMPARTMENT_OCID>'}
```

Grant chat inference in the target GenAI compartment specified by
`OCI_COMPARTMENT_ID`. The policy uses the compartment **name**:

```text
Allow dynamic-group accord-reviewers to use generative-ai-chat in compartment <GENAI_COMPARTMENT_NAME>
```

Create the policy at a scope that can grant access to that compartment. The
container's compartment and target GenAI compartment may differ. For a non-default
identity domain, use `'DOMAIN_NAME'/'accord-reviewers'` as the qualified group name.
See Oracle's [container dynamic-group example](https://docs.oracle.com/en/learn/container-instances-compute/index.html)
and [GenAI API permissions](https://docs.oracle.com/en-us/iaas/Content/generative-ai/model-permissions.htm).

The chat-only deployment needs no embedding or Object Storage permission.
If enabling embeddings later, grant `use generative-ai-text-embedding` in the
embedding request's target compartment. Scope optional object-read permission to
the intended bucket. Keep model, bucket, and database credentials out of source
control.

## Configure the protected workbench

Set these environment variables on the container:

```text
REVIEW_MODE=oci
OCI_AUTH_TYPE=RESOURCE_PRINCIPAL
OCI_COMPARTMENT_ID=<complete target GenAI compartment OCID>
OCI_GENAI_ENDPOINT=https://inference.generativeai.us-chicago-1.oci.oraclecloud.com
OCI_CHAT_MODEL_ID=cohere.command-a-03-2025
OCI_CHAT_FORMAT=COHERE
ACRCR_DATA_DIR=/app/.runtime
WORKBENCH_REQUIRE_AUTH=1
WORKBENCH_ACCESS_TOKEN=<generated secret of at least 24 characters>
```

Check current [model availability](https://docs.oracle.com/en-us/iaas/Content/generative-ai/pretrained-models.htm)
for your endpoint, region, and tenancy. Leave embedding/database/bucket settings
unset for the initial chat test. Use a password manager or secure random generator
for the workbench secret. Do not put it in URLs or commit it.

`WORKBENCH_REQUIRE_AUTH=1` is explicit here and also set by the Docker image. OCI
mode independently rejects startup without a secret of at least 24 characters;
setting this flag to `0` does not disable OCI-mode authentication. Middleware
requires HTTP Basic authentication for all routes except `/healthz`, with username
`accord` and the configured secret as password. This is a shared pilot password,
not enterprise user identity.

## Configure networking and storage

The container needs DNS and outbound TCP 443 to the inference endpoint. Image-pull
connectivity and inference connectivity are separate checks. Exposing port 8000 in
the Dockerfile does not open an OCI security rule.

Complete the [HTTPS setup guide](https-setup.md) before remote login. It covers
load-balancer creation, backend IP and health checks, NSGs, certificate import,
HTTPS listener, and DNS. It terminates client TLS and forwards HTTP over the
restricted private network to port 8000. Basic authentication requires TLS for
remote use; the image itself does not enable TLS. Configure the OCI HTTP health check explicitly as
`GET /healthz` on port 8000; do not assume OCI imports the Docker health check.

SQLite defaults to `/app/.runtime/acrcr.sqlite3`. Container-local storage is
ephemeral; [restarting an instance can lose ephemeral data](https://docs.oracle.com/en-us/iaas/Content/container-instances/restarting-a-container-instance.htm).
Export disposable demo results before replacing the instance. For business use,
provide durable document/report storage, test restart/restore, and implement
retention and backup controls. The Oracle adapter stores vectors only and does
not migrate SQLite review records.

## Verify authentication and a live model review

Set your HTTPS base address:

```sh
export ACCORD_BASE_URL='https://YOUR_CONFIGURED_HOSTNAME'
# Expected 200: public, minimal liveness response.
curl -sS -o /dev/null -w '%{http_code}\n' "$ACCORD_BASE_URL/healthz"
# Expected 401: missing authentication.
curl -sS -o /dev/null -w '%{http_code}\n' "$ACCORD_BASE_URL/api/status"
# Expected 200: prompts for the workbench password.
curl --fail-with-body --user accord "$ACCORD_BASE_URL/api/status"
```

Also verify that incorrect credentials receive 401 and that `/`, `/docs`, and
`/api/documents` reject unauthenticated access. These checks verify the running
instance; inspecting the Dockerfile alone does not verify deployment settings.

Sign in to the browser, select the synthetic payment-conflict SOW, and run a review.
This makes billable OCI calls. Inspect the source quote, policy ID, proposed
wording, and Activity. In the exported JSON, check `mode: oci`,
`review_status: completed`, and an empty `execution_errors` list. A report may be
created with HTTP 201 even if execution was partial or failed. Open questions can
remain valid on a completed run.

Upload a short synthetic evidence document, select it on the contract, and run
again. Confirm the new report records its ID and digest and retains the prior
review. Its authenticity and effect on the interpretation require human review.

The automated suite uses mocked OCI responses. Live inference, access protection,
and durable recovery must be checked on your own deployment. The [release verification record](release-verification.md) distinguishes local
checks from unverified live OCI and TLS deployment. The blog
uses deterministic fixture output and makes no release-pinned live OCI claim.
