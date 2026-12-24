# Oracle DevRel publication handoff

## Current status

The source, technical notebook, HTTPS guide, and release verification are ready in
[the staging repository](https://github.com/k-jaw/accord). GitHub rejected creation
of `oracle-devrel/accord` because the authenticated `k-jaw` account lacks
`CreateRepository` permission. No Oracle-owned repository was created or uploaded.
A personal repository does not meet the blog's official-hosting requirement.

An Oracle DevRel maintainer needs to create the destination and grant `k-jaw`
write access, or import the project using an authorized account. Confirm the
approved destination name and complete the organization's repository, licensing,
and contribution requirements before publication.

## Files to host together

- [Source and setup](../README.md)
- [Technical notebook](../notebooks/accord-contract-review.ipynb)
- [Blog](building-contract-review-with-oci-generative-ai.md)
- [HTTPS configuration](https-setup.md)
- [Release verification](release-verification.md)
- [Machine-readable release results](verification-v0.2.0.json)

The application sources match v0.2.0. The notebook and corrected documentation
are later additions, so retain the original release tag and push the main branch
as well. After creating an empty destination repository, an authorized maintainer
can use the following commands, substituting its approved URL:

```sh
git clone https://github.com/k-jaw/accord.git
cd accord
git remote add oracle-devrel https://github.com/oracle-devrel/APPROVED_REPOSITORY.git
git push oracle-devrel main
git push oracle-devrel v0.2.0
```

Do not force-push into an existing repository. If DevRel provides a directory in
an existing repository instead, follow its contribution workflow and submit the
project and notebook together.

## Before the blog is cleared

1. Confirm source and notebook URLs resolve under Oracle or Oracle DevRel hosting.
2. Update the blog, README, clone command, and release links to that actual
   destination. Remove the temporary hosting-status note from the blog.
3. Verify the notebook renders at its official URL. Its default cells were
   executed sequentially in Python; a Jupyter-kernel run remains a separate check.
4. Preserve the verification limits: 40 release tests and local smoke/auth checks
   passed, but live OCI, deployed authentication, TLS provisioning, a fresh
   dependency installation, and the image build were not verified in this review.
5. If a live result is required for publication, deploy the tagged application,
   complete HTTPS setup, exercise protected routes and a synthetic OCI review,
   and record the image digest, source revision, model/region, and redacted
   report. Do not publish credentials or real contract contents.
