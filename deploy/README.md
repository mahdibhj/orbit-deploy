# Deploying Orbit itself

One small server (2 GB is plenty), Docker Compose, Traefik for HTTPS. Orbit then deploys everything else.

## Before the first deploy

1. A Linux server with Docker Engine and Compose >= 2.24.4. Open ports 80 and 443 (and 22 from your address).
   A Hetzner CX22 or a DigitalOcean 2 GB droplet is enough. Keep Orbit on its own machine: it should survive the
   servers it manages.
2. DNS: an `A` record for Orbit's domain (`orbit.example.com`) pointing at that server.
3. `git clone` this repository to `/srv/orbit`, then:
   ```sh
   sh deploy/init-env.sh .env.production.example .env   # generates every secret
   nano .env                                            # fill the REPLACE_ values left (domain, e-mail)
   ```
4. **Back up `FERNET_KEY` offline** (password manager), apart from the server and its backups. Every cloud token,
   SSH key and environment variable Orbit stores is encrypted with it.
5. Narrow `ORBIT_ALLOWED_IPS` to your office / VPN if you can: the UI is the key to every server you own.
   Webhooks (`/api/v1/hooks/`) stay public on purpose; they are signed or tokened.

## Deploy / update

```sh
git pull
sh deploy/deploy.sh   # backup first (if running), then build and start; migrations run when the backend starts
```

Then open `https://orbit.example.com`: the first screen creates the owner account.

## Backups of Orbit

`sh deploy/backup.sh` writes `backups/orbit-db-*.sql.gz` (14 days). Schedule it and copy the folder off the machine:

```cron
0 4 * * *  cd /srv/orbit && sh deploy/backup.sh >> /var/log/orbit-backup.log 2>&1
```

Restore on a fresh machine: start postgres, `gunzip -c backup.sql.gz | docker compose ... exec -T postgres psql -U orbit -d orbit`,
put the **same** `FERNET_KEY` in `.env`, then `sh deploy/deploy.sh`.

## First start checklist

- `https://orbit.example.com/login` answers over HTTPS; `http://` redirects.
- `https://orbit.example.com/api/v1/health/` answers 404 from outside (only the hooks are public); inside:
  `docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/api/v1/health/').read())"`.
- Create the owner, then **Settings → Security → two-factor authentication**.
- Infrastructure → Backup storage: add a bucket, so your apps' backups leave their servers.
