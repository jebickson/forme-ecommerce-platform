# Docker optimization and container security

## Failure evidence

The previous hardened restart reached 18 healthy containers. On 11 December the seven PostgreSQL instances, RabbitMQ and other dependencies exited together around 01:50 UTC. Docker recorded exit code 255 and `OOMKilled=false` for the inspected PostgreSQL and RabbitMQ containers. The Docker VM log recorded a cancelled context at 01:50:04, containerd starting at 01:50:05 and the Docker daemon loading containers at 01:50:09. Its API listened again at 01:50:58. The dependencies had Docker restart policy `no` and stayed down after the daemon restarted. Their absence explains the application startup failures and unhealthy Cart Service. A backup poll immediately before the restart also failed to reach its source. The trigger for the daemon restart remains unknown. The hardened Compose overlay now restarts persistent infrastructure unless it was deliberately stopped and allows more time for graceful shutdown. Existing main containers still use the previous configuration until recreated.

The latest observed WSL backend is WSL 2. Docker reported 8 CPUs and about 3,566 MiB memory. Windows reported 7,480 MiB total. No user `.wslconfig` was found. Docker Desktop and WSL allocations were left unchanged.

## Runtime measurements and limits

The before column is the archived single Docker memory sample in `performance-resources-after.txt`. It is an idle or lightly used observation. The lightweight column is a configured ceiling and requires workload verification. The interrupted main environment had only an unhealthy Cart Service, at 71.93 MiB. That measurement is excluded from any before/after comparison.

| Container or service | Before MiB | Lightweight limit MiB |
| --- | ---: | ---: |
| User | 113.70 | 192 |
| Product | 171.90 | 320 |
| Cart | 53.62 | 128 |
| Order | 100.70 | 224 |
| Payment | 92.73 | 160 |
| Delivery | 110.00 | 176 |
| Notification | 94.77 | 192 |
| Support | 97.83 | 176 |
| PostgreSQL Users | 16.11 | 112 |
| PostgreSQL Products | 28.55 | 112 |
| PostgreSQL Orders | 20.00 | 112 |
| PostgreSQL Payments | 16.61 | 112 |
| PostgreSQL Delivery | 16.00 | 112 |
| PostgreSQL Notifications | 20.16 | 112 |
| PostgreSQL Support | 16.94 | 112 |
| Redis | 10.03 | 160 |
| RabbitMQ | 54.16 | 320 |
| Mailpit | 19.68 | 64 |
| Next.js | Unmeasured | 384 |
| Caddy | Unmeasured | 64 |

The isolated lightweight configuration totals **3,344 MiB** across all 20 containers. Seven databases remain separate. PostgreSQL keeps 16 MiB shared buffers and 40 connections per instance. Redis keeps AOF and rejects writes at 80 MiB rather than evicting carts or authentication state. RabbitMQ limits Erlang schedulers and applies a 160 MiB memory alarm. FastAPI uses a single worker. Product numerical threads are limited to one. Next.js runs the standalone server with a 224 MiB V8 old-space setting. The build uses two Next.js workers without changing the application design. Existing observability remains opt-in through its own Compose files.

Record a comparable after sample only once the isolated stack is healthy and serving the same fixture:

```powershell
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $(docker ps -q --filter 'label=com.docker.compose.project=shop-demo-lite-local')
```

## Image and vulnerability handling

Python images track the explicit Debian Trixie slim variant and apply available Debian updates at build time. The frontend retains Node 22 on Bookworm slim and uses a patched shared base for its build and standalone stages. Dependencies are installed before copying source. API code stays root-owned while processes run as the original non-root users. Invoice and attachment locations remain writable. Python package installation tools and bundled ensurepip wheels are removed from runtime filesystems. The frontend runtime uses the standalone server and omits npm, npx and Corepack. Both updated base tags had Linux AMD64 and ARM64 registry manifests. Application builds and runtime verification on ARM64 are still required.

| Earlier advisory group | Disposition |
| --- | --- |
| OpenSSL `CVE-2026-107494` and `CVE-2026-124709` | Debian provides Trixie fixes at `3.5.10-1~deb13u1`. |
| glibc `CVE-2026-136270` | Debian provides Trixie security packages at `2.41-12+deb13u6`. |
| zstd `CVE-2026-124851` | Debian provides a Trixie fix at `1.5.7+dfsg-1+deb13u1`. |
| setuptools `CVE-2025-47273` | The old image reports no installed standalone setuptools distribution. Pip's vendor manifest declares setuptools 70.3.0. Remove pip from the runtime and verify the resulting image with Trivy. |
| SQLite `CVE-2026-119373` and util-linux `CVE-2026-76642` | Debian’s tracker still lists the Trixie packages as affected. Retain the distro-maintained runtime packages and record any remaining scanner findings. |
| Other SQLite, ncurses, util-linux, ACL, systemd and Perl entries | The earlier scan reported further entries. Their current disposition depends on the rebuilt image and advisory database. Missing fixed versions in the earlier scan are tracked as unresolved until rechecked. |

[Debian OpenSSL advisories](https://security-tracker.debian.org/tracker/source-package/openssl) · [glibc](https://security-tracker.debian.org/tracker/CVE-2026-136270) · [zstd](https://security-tracker.debian.org/tracker/CVE-2026-124851) · [SQLite](https://security-tracker.debian.org/tracker/CVE-2026-119373) · [util-linux](https://security-tracker.debian.org/tracker/source-package/util-linux)

The earlier Trivy run found 57 high findings per image across seven scanned backend images. The same unfiltered offline Trivy run against the Cart candidate reported **187 total, 47 high and zero critical**, compared with **248 total, 57 high and zero critical** before. Setuptools findings dropped to zero. The 47 remaining high findings span 11 advisories and the cached database supplied no fixed version for them. This includes ncurses, SQLite, systemd/udev, ACL, util-linux binary packages and Perl. The scanner counted multiple binary packages from the same source package. The other candidate images still require scans against refreshed advisories. No ignore rule or severity override was added.

### Image sizes and verification

| Image | Previous local image | Candidate image |
| --- | ---: | ---: |
| Cart | 285,819,927 bytes | 291,705,831 bytes |
| User | 331 MB | Build pending |
| Product | 681 MB | Build pending |
| Order | 375 MB | Build pending |
| Payment | 325 MB | Build pending |
| Delivery | 320 MB | Build pending |
| Notification | 327 MB | Build pending |
| Support | 324 MB | Build pending |
| Frontend | No comparable tagged baseline | Build pending |

Cart gained 5,885,904 bytes, approximately **2.1%**, in Docker's image size metric. Package-manager removal and root-owned app layers reduce the runtime attack surface. The current image size also counts the patched Debian layer and inherited lower layers. No overall image or RAM reduction has been measured. The Cart candidate runs as UID 1000 and contains glibc `2.41-12+deb13u6`, OpenSSL `3.5.10-1~deb13u1` and zstd `1.5.7+dfsg-1+deb13u1`. All **13 Cart tests** passed against disposable Redis. Hardened Compose and the 20-service lightweight model validated. All **6 cloud configuration tests** and **18 backup tests** passed.

Frontend TypeScript checking passed. Main startup, a comparable post-change RAM sample, encrypted backup execution, the production build and browser tests remain pending under the host memory limit. The backend build retry reached only 800 MiB free against its 850 MiB candidate-build threshold. The Windows backup schedule is enabled. Its last verified Drive snapshot remains `f57cd44d`. The latest recorded attempted transfer reports `source_unavailable`. Scheduler polls can return zero when no retry is due. No backup or live data was changed during this work.

## Lightweight local startup

Use an unused `shop-demo-lite-*` project name. The isolated configuration uses its own volumes and credentials, loopback HTTPS, Mailpit and the Razorpay fixture. The full main or cloud deployment guard remains in force for its respective mode. The lightweight runner requires 7,000 MiB total host memory, 2,000 MiB currently available, and 3,500 MiB for the Docker engine. Builds require 2,500 MiB available before every image.

```powershell
$Python = (Get-ScheduledTask -TaskName 'JebicksonShop Backup').Actions[0].Execute
$Project = 'shop-demo-lite-local'
& $Python infrastructure/cloud/manage.py $Project --lightweight init
& $Python infrastructure/cloud/manage.py $Project --lightweight validate
& $Python infrastructure/cloud/manage.py $Project --lightweight build
& $Python infrastructure/cloud/manage.py $Project --lightweight bootstrap
& $Python infrastructure/cloud/manage.py $Project --lightweight start
```

Open `https://localhost:3444`. For shutdown use `manage.py shop-demo-lite-local --lightweight stop`. Keep the main backup schedule, volumes and environment files separate. Use the existing backup-aware procedure for changes to installed main migrations. For the cloud deployment use the existing runbook's recommended 2 OCPU and 12 GiB host, and validate the provider's free availability before provisioning. The lightweight limits describe local development, not production capacity. [Cloud runbook](CLOUD_DEPLOYMENT.md) · [Backup runbook](BACKUP.md)
