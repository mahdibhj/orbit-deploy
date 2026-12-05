# Orbit

**Deploy, back up and scale your Docker Compose apps on Hetzner, DigitalOcean, AWS, OVHcloud or your own servers.**
A self-hosted, open-source control plane for Docker Compose projects, with first-class support for the Django +
Next.js + Postgres + Redis + Celery stack behind Traefik.

![A deployment in Orbit: every pipeline step, its duration and the live log](docs/screenshots/deployment.png)

```
browser ──► proxy ──┬─ /ws/*            ──► backend  (ASGI: Django + Channels: live deployment logs)
                    ├─ /api/v1/hooks/*  ──► backend  (Git webhooks, CI deploy hook: the only public API)
                    └─ /*               ──► frontend (Next.js, the BFF)
                                               └──► backend ──► postgres / redis
                           celery (default) + celery-deploys (SSH pipelines) + celery-beat (every minute)
                                               │
                                     SSH ──────┴──────► your servers: git, docker compose, pg_dump, ufw
```

## What it does

| | |
|---|---|
| **Servers** | Creates machines on Hetzner Cloud, DigitalOcean, AWS EC2 (Elastic IP + security group) or OVHcloud Public Cloud (signed OVH API, flavors resolved per region, hourly billing), or adopts any Ubuntu/Debian box over SSH. Installs Docker, Compose, ufw (22/80/443), fail2ban, unattended upgrades, bounded Docker logs, swap on small machines; turns off SSH passwords. Pins the SSH host key. Resize (vertical scaling), reboot, delete, firewall editor, live CPU/memory/disk/containers charts. |
| **Deployments** | One pipeline per release, streamed live: connect → fetch the code → write `.env` (mode 600) → backup → build → tests → release → health check (containers + HTTP through the proxy, TLS included, DNS-independent). A failed build or test never touches the live version; a failed release **rolls back** on its own. One deployment per environment at a time; quick successive pushes collapse into the latest. Redeploy, roll back to any live version, cancel. |
| **CI/CD** | Push-to-deploy (GitHub `X-Hub-Signature-256`, GitLab token), or *deploy after CI passes*: Orbit generates the GitHub Actions workflow (your Django tests, `tsc`, lint) whose deploy job waits for the deployment and fails if it fails. Read-only deploy keys for private repositories. |
| **Variables** | Paste `.env.production.example`: Orbit generates every `REPLACE_generate` (Django key, Fernet key, passwords), resolves `REPLACE_same_as_X` inside URLs, fills your domain, e-mail and IP, and asks only for third-party keys, with a hint where to find each one. Secrets masked; revealing one is journaled. Pre-deploy checks block what should never reach production: development settings, `DEBUG` on, a placeholder left, a local or tunnel address, a test Stripe/Clerk key. |
| **Backups** | Per environment: cron schedule, Postgres dump + data folders (`volumes/media`, `volumes/private`), verified (gzip, size, SHA-256), copied off-site to OVHcloud Object Storage, S3, DigitalOcean Spaces, Cloudflare R2, Backblaze or MinIO, with retention on both sides. A backup before every update. One-click restore that first takes a safety backup. Presigned downloads. |
| **Reference data** | What the app needs to work and no usage creates (a catalog, price lists, feature flags…), authored on one machine and carried to every environment: [`tools/push_reference.py`](tools/push_reference.py), copied into your app, uploads only the files object storage lacks (presigned URLs, no storage key on the laptop), Orbit publishes the release once every file is there, applies it at once to deployed environments and at the next deployment to the others (new step after the health check). Your app provides the export and import commands (it decides what travels, and should match rows by natural key and never touch usage data); an older database waits for its deployment. |
| **Scaling** | Replicas per stateless service through Orbit's own compose overlay (`container_name: !reset null`, `deploy.replicas`), started one copy first so a migrating start command runs once. Databases, the proxy and schedulers are protected from scaling. Autoscaling rules (per-copy CPU/memory, sustained window, cooldown) that **recommend a resize** instead of adding useless copies when the machine itself is saturated. |
| **Regions** | Every region of every provider by default. Restrict and order them by country with `ORBIT_MARKETS` in `.env` (for instance `ORBIT_MARKETS=CA,US`: Canada first, then the US). OVHcloud Canada, US and Europe accounts. |
| **Infrastructure** | Cloud accounts, backup storage, the installation's SSH key, a map of what runs where, and the monthly cost. |
| **Team** | Owner / admin / developer / viewer. Own accounts (Argon2), authenticator-app 2FA, invitation links shown once, sessions list, full activity journal, Slack/Discord/webhook notifications. |
| **Demo cloud** | Simulated servers, deployments, metrics and backups, end to end. Learn Orbit for free before connecting a real cloud. |

![A project in Orbit: where it runs, its domain, its services and the pre-deploy checks](docs/screenshots/project.png)

## Run it locally

```bash
sh deploy/init-env.sh .env.example .env     # generates every secret (Git Bash on Windows works)
docker compose up --build
```

Open <http://localhost:8090>, create the owner account, then **New project** → *Demo cloud* to see a full deployment
without spending anything. Deploying a real repository: pick Hetzner/DigitalOcean/AWS/OVHcloud (or your own server), a
template (**Django + Next.js**, Next.js, Django, or any Compose project), and press *Load from GitHub* (or paste your
`.env.production.example`).

Development overlay (hot reload): `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`.

Without Docker (SQLite, tasks inline, demo cloud):

```bash
cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
DJANGO_SETTINGS_MODULE=config.settings.local .venv/Scripts/python manage.py migrate
DJANGO_SETTINGS_MODULE=config.settings.local .venv/Scripts/python -m uvicorn config.asgi:application --port 8001
cd ../frontend && npm install && BACKEND_INTERNAL_URL=http://127.0.0.1:8001 npx next dev -p 3001
```

`next dev` has no WebSocket proxy: the live screens fall back to polling.

### Tests

```bash
cd backend && DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test   # no Postgres/Redis/network/cloud
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```

The backend suite runs every flow against the demo cloud: setup, MFA, invitations, roles; the wizard launch going live;
the env filler and pre-deploy checks; build failure (live untouched), release failure (rollback),
waiting deployments, signed webhooks, CI deploy hook; backups, pre-deploy backup, restore with safety backup; scaling
guards and autoscaling decisions.

## Deploying Orbit

See [`deploy/README.md`](deploy/README.md): one small server, `sh deploy/init-env.sh`, `sh deploy/deploy.sh`.

## How Orbit runs your app on a server

- Code in `/srv/orbit/<project>-<environment>`, cloned with the project's deploy key (`/root/.orbit/keys/`).
- `.env` written at each deployment from Orbit's encrypted variables, mode 600.
- `docker compose -f <your files> -f .orbit/docker-compose.orbit.yml …`: your compose files in your order
  (`docker-compose.yml` + `docker-compose.prod.yml` for the Django + Next.js template, which keeps
  `docker-compose.override.yml` out), plus Orbit's overlay for replicas.
- Backups in `/var/backups/orbit/<project>-<environment>/`, then off-site.
- Reference data in `/var/lib/orbit/reference/<project>-<environment>/` (content-addressed: a new release downloads only new files),
  imported by a one-off container of the app (`--label traefik.enable=false`, so the proxy never sends it visitors).
- The template's preparation runs before the first start (Django + Next.js: `volumes/*` folders owned by uid 10001,
  `acme.json` mode 600).

## Known limits, honestly

- Horizontal scaling is **on one server** (Compose replicas behind Traefik). Spreading one environment over several
  machines needs a load balancer and a shared database host: not done yet.
- A compose file that sets `container_name` on every service (or a fixed Traefik constraint) allows one environment
  of that project per server. Orbit's overlay lifts `container_name` only for scaled services.
- The health check, rollback and restore talk to the stack through Compose; a project that does not use Compose is
  out of scope.
- AWS prices shown are us-east-1 on-demand estimates. OVHcloud prices come from its public catalog, excluding VAT.
- OVHcloud resizes can only grow the disk: going back to a smaller flavor needs a new server.

## Layout

```
backend/
  config/            settings (base/development/production/local/test + boot-time secret validation), asgi, celery, urls
  apps/accounts/     users, roles, Argon2, TOTP, opaque sessions (hashed), invitations
  apps/audit/        the activity journal (+ live feed)
  apps/providers/    cloud accounts and drivers: hetzner, digitalocean, aws, ovh, demo
  apps/servers/      SSH key, servers, bootstrap/cloud-init, SSH + simulated executors, metrics, firewall
  apps/projects/     projects, environments, variables, templates, env filler, pre-deploy checks, CI workflow generator
  apps/deployments/  the pipeline (runner.py), compose overlay, webhooks + deploy hook, service logs/restart/stop
  apps/backups/      storage targets, policies, backups, restores
  apps/refdata/      reference data: push hooks (presigned uploads), releases, syncs, the deployment's `reference` step
  apps/scaling/      replicas, autoscaling rules and decisions
  apps/notifications/ Slack / Discord / webhook channels
  apps/realtime/     WebSocket auth (session cookie), consumers
tools/
  push_reference.py  the client your app runs to push reference data (standard library only)
frontend/
  app/(app)/         overview, new (the launch wizard), projects, servers, deployments, backups, infrastructure, activity, settings
  app/api/bff/       the browser's only door to the backend
  app/api/session/   sign-in / setup / invitation / sign-out (httpOnly cookie)
  components/        ui kit, layout (sidebar, ⌘K palette), domain and project tabs
```

## License

[MIT](LICENSE)
