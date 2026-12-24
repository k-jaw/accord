# Configure HTTPS for the Accord workbench

Complete this setup before sending a workbench password or document to a remote
instance. The application image serves HTTP on port 8000; it does not create a TLS
listener. This guide terminates client TLS at an OCI Load Balancer and forwards
HTTP to the container's private IP over the restricted VCN network. It does not
encrypt that internal hop. If your policy requires TLS on both hops, configure a
TLS-capable backend proxy and backend certificate verification before use.

## Prerequisites

Have a running protected Accord container, its private IP, a hostname you control
(such as `accord.example.com`), and permission to manage OCI Load Balancing,
network rules, certificates, and DNS. Obtain a publicly trusted CA certificate
whose subject alternative names include that hostname. Keep its private key and
certificate chain outside Git. Certificate issuance and DNS changes depend on
your organization's providers; use their approved procedures.

## 1. Create the load balancer and backend

In the OCI Console, open **Networking > Load balancers** and create a public,
HTTP-capable Load Balancer in the same VCN as the container, using a public regional
subnet with the required internet-gateway route. Use the Load Balancer service,
rather than a Network Load Balancer, for the HTTPS listener described here.

Create a backend set with an HTTP backend. Add the container's **private IP**
manually and set its port to **8000**. Set the health check to **HTTP**, port
**8000**, path **`/healthz`**, and expected status **200**. This endpoint is public
liveness only and does not make model calls. Confirm the backend becomes healthy.
See Oracle's [load balancer creation steps](https://docs.oracle.com/en-us/iaas/Content/Balance/Tasks/managingloadbalancer_topic-Creating_Load_Balancers.htm)
and [backend server setup](https://docs.oracle.com/en-us/iaas/Content/Balance/Tasks/create_backend_server.htm).

## 2. Restrict the network path

Attach a frontend NSG to the load balancer and an application NSG to the container
VNIC. Configure stateful rules for this traffic:

| Resource | Direction | Source or destination | TCP destination port |
| --- | --- | --- | --- |
| Load balancer NSG | Ingress | Approved reviewer CIDRs | 443 |
| Load balancer NSG | Egress | Application NSG | 8000 |
| Application NSG | Ingress | Load balancer NSG | 8000 |

Retain the container's DNS and outbound HTTPS access to OCI inference. Remove any
existing public ingress rule for container port 8000, including rules in security
lists and other NSGs. Rules are additive: adding a restricted NSG does not override
an existing broad allow rule. Use the private IP as the backend even if the
container still has a public IP. See Oracle's [listener network-rule instructions](https://docs.oracle.com/en-us/iaas/Content/Balance/Tasks/managinglisteners_topic-Enabling_Listeners_to_Accept_Traffic.htm)
and [NSG concepts](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/networksecuritygroups.htm).

## 3. Import the certificate and create the HTTPS listener

Use OCI Certificates to import the CA-issued certificate, its chain, and private
key. The operator and load-balancer integration need access to the chosen
certificate. Follow the complete [certificate import procedure](https://docs.oracle.com/en-us/iaas/Content/certificates/importing-certificate.htm).

On the load balancer, create a listener with protocol **HTTPS**, port **443**, the
imported certificate, and the Accord backend set. Choose a TLS configuration that
permits TLS 1.2 or later and matches your organization's requirements. Configure an
idle timeout appropriate for synchronous reviews, for example 600 seconds for the
short synthetic case; a long review can take longer. Keep the public `Host` and
`Authorization` headers intact, and do not add a host-rewrite rule. The application
checks the request origin for writes. See Oracle's [HTTPS listener instructions](https://docs.oracle.com/en-us/iaas/Content/Balance/Tasks/managinglisteners_topic-Creating_Listeners.htm).

No port 80 listener is needed. If you configure an HTTP-to-HTTPS redirect later,
reviewers should still begin at the HTTPS URL rather than send credentials to
HTTP. Arrange certificate-expiry monitoring and renewal with your certificate
owner.

## 4. Point DNS at the load balancer and verify

Create a DNS A record for the certificate hostname pointing to the load balancer's
public IPv4 address, using your DNS provider. Wait for that record to resolve to
the intended address. Use the hostname, rather than the raw IP, so certificate
hostname verification succeeds.

From an allowed client network, run:

```sh
export ACCORD_BASE_URL='https://accord.example.com'
# Expected 200 with successful certificate and hostname validation.
curl --fail-with-body "$ACCORD_BASE_URL/healthz"
# Expected 401, demonstrating that the application is reachable but protected.
curl -sS -o /dev/null -w '%{http_code}\n' "$ACCORD_BASE_URL/api/status"
# Expected 200; enter the workbench password when prompted.
curl --fail-with-body --user accord "$ACCORD_BASE_URL/api/status"
```

Do not use `curl -k` or accept a browser certificate warning. If a request fails,
check DNS, certificate hostname/chain/expiry, the 443 listener, backend health, and
network rules. Verify that unauthenticated `/`, `/docs`, and `/api/documents`
requests also return 401, and that incorrect credentials are rejected. Open the
HTTPS workbench and run a synthetic review, including an upload, to confirm write
requests pass through the proxy correctly.

This setup is documented guidance. It has not been provisioned or tested in a
live OCI tenancy for the release verification. See [the verification record](release-verification.md)
for the checks that were actually run.
