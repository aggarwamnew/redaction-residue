# Redaction Residue — deployment

Reference for standing the demo up on a single small VM. Written generically: the live
host, address and credentials are not in this repo and should not be added to it.

## Shape

```
VM:      e2-class, 1 vCPU, 4GB, Ubuntu 24.04 LTS, 20GB disk
Ports:   80 and 443 only
App:     gunicorn on 127.0.0.1:8080, systemd, never on a public port
Front:   Caddy, automatic TLS, HTTP basic auth
Cost:    around $16/month
```

**Why 4GB.** Presidio loads spaCy `en_core_web_lg`, roughly 445MB on disk and near 1GB
resident. 2GB runs but leaves no headroom.

**Why a hostname rather than a bare IP.** Let's Encrypt issues certificates for names, not
for addresses, so an IP-only deployment means plain HTTP and a browser warning. On a page
about redacting health data that undercuts the artifact before anyone reads it. A wildcard
resolver such as `sslip.io` or `nip.io` maps `<dashed-ip>.sslip.io` to the address with no
DNS records to create, and Caddy provisions against it automatically. Swapping in a real
subdomain later is one line in the Caddyfile plus an A record.

⚠️ That convenience has a dependency: the hostname resolves only while that free service
does. The VM is unaffected, but the certificated URL is not something to build anything
durable on.

## Security posture

| | |
|---|---|
| Public ports | 80 and 443 only, restricted by network tag |
| App | bound to `127.0.0.1`. Not reachable from the internet — verify it |
| Auth | HTTP basic auth at the proxy. **A certificate's hostname is published to Certificate Transparency logs the moment it is issued**, so the URL is discoverable whether or not it is shared. Behind it sits a metered vendor endpoint, which is the thing worth protecting |
| Credentials | root-owned `0600` env file, injected by systemd. Never in the repo; `.env` is gitignored with a pre-commit hook behind it |
| Logging | gunicorn access log to `/dev/null`, Werkzeug silenced. No text, no spans, no lengths, no hashes |
| Documents | rendered and extracted in the browser; only text is sent. The one exception is the opt-in vendor route, which the page names explicitly and reports afterwards |

## Provision

```bash
ZONE=…; REGION=…

gcloud compute addresses create residue-demo-ip --region=$REGION
gcloud compute instances create residue-demo \
  --zone=$ZONE --machine-type=e2-medium \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
  --boot-disk-size=20GB --address=residue-demo-ip --tags=residue-demo

gcloud compute firewall-rules create residue-demo-web \
  --allow=tcp:80,tcp:443 --target-tags=residue-demo --source-ranges=0.0.0.0/0
```

Then on the box: a venv with `flask gunicorn requests presidio-analyzer`, plus
`python -m spacy download en_core_web_lg`; Caddy from its apt repository; a systemd unit
binding gunicorn to `127.0.0.1:8080` with `EnvironmentFile=/etc/residue-demo.env`.

⚠️ **Write the Caddyfile as a file and copy it.** A bcrypt hash is full of `$`, and pasting
one through a shell heredoc silently produces an empty password. Caddy then refuses to
start and the site goes down, which is how this was found.

## Redeploy

Bundled samples are precomputed before upload, because the vendor arm in them is a fixed
artifact rather than a live call.

```bash
python3 service/build_samples.py --vendor         # needs a local .env
gcloud compute scp --zone=$ZONE --recurse residue service residue-demo:~/app/
gcloud compute ssh residue-demo --zone=$ZONE --command="sudo systemctl restart residue-demo"
```

## Teardown

Run all three. The instance carries the vendor credentials, so stopping it is not the same
as removing it.

```bash
gcloud compute instances delete residue-demo --zone=$ZONE --quiet
gcloud compute addresses delete residue-demo-ip --region=$REGION --quiet
gcloud compute firewall-rules delete residue-demo-web --quiet
```

Then revoke the vendor credentials at source, since a copy also exists in the local `.env`.
