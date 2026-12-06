# AWS EC2 API Deployment

This deploys the FastAPI API and its PostgreSQL, OpenSearch, and Redis dependencies to an Ubuntu 24.04 `t3.medium` EC2 instance. Caddy terminates public HTTPS. The Next.js frontend remains deployed on Vercel; this workflow does not build or deploy frontend changes.

## 1. Prepare the EC2 instance and DNS

1. Launch an Ubuntu Server 24.04 LTS `t3.medium` instance and allocate/associate an Elastic IP. Permit inbound TCP `22` only from trusted admin/CI addresses, and TCP `80`/`443` from the internet. Do not expose ports `8000`, `5432`, `6379`, or `9200`.
2. In Namecheap, open **Domain List → Manage → Advanced DNS** and add an **A Record**:
   - **Host:** `api-arxiv`
   - **Value:** the EC2 Elastic IP
   - **TTL:** Automatic
3. Use the resulting hostname, for example `api-arxiv.example.com`, as `API_DOMAIN`. Wait until DNS resolves to the Elastic IP before requesting the first Caddy certificate.

## 2. Bootstrap the host

Copy the repository bootstrap script to the instance and run it as root:

```bash
sudo bash ec2-bootstrap.sh
```

The script is idempotent: it configures and enables a 4 GB `/swapfile`, installs Docker Engine/Compose and Caddy, clones the repository to `/home/ubuntu/ArxivPaperCurator` if it is absent, installs the Caddy site, and installs a managed `ubuntu` crontab entry at **06:00 UTC every day**. The cron command runs an Airflow `dags test` for `arxiv_paper_ingestion` in a one-shot container, so an idle Airflow service does not consume RAM. Output is appended to `/home/ubuntu/airflow-daily.log`.

The scheduled DAG is manually executed for the current UTC date; its fetch task selects the preceding day. This daily cron is separate from the DAG's weekday scheduler setting and runs it every day as requested.

Set the Caddy hostname before starting/reloading Caddy:

```bash
sudo tee /etc/caddy/caddy.env >/dev/null <<'EOF'
API_DOMAIN=api-arxiv.example.com
EOF
sudo chown root:caddy /etc/caddy/caddy.env
sudo chmod 0640 /etc/caddy/caddy.env
sudo systemctl restart caddy
```

The installed Caddy configuration is `/etc/caddy/Caddyfile` (from [`deploy/Caddyfile`](../deploy/Caddyfile)); it proxies to loopback port `8000` and uses `flush_interval -1` so streaming responses are flushed immediately. Caddy automatically obtains and renews Let's Encrypt certificates. Allow Caddy outbound internet access for ACME.

## 3. Production environment

Create `/home/ubuntu/ArxivPaperCurator/.env` with production values. Do not commit this file. At minimum configure:

```dotenv
DEBUG=false
ENVIRONMENT=production
API_DOMAIN=api-arxiv.example.com
CLERK_JWKS_URL=https://<your-clerk-frontend-api>/.well-known/jwks.json
CORS_ORIGINS=https://<your-vercel-production-domain>

# Production Compose maps this input to the backend's POSTGRES_DATABASE_URL setting.
POSTGRES__DATABASE_URL=postgresql+psycopg2://rag_user:<strong-url-encoded-password>@postgres:5432/rag_db
POSTGRES_PASSWORD=<same-strong-database-password>
AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=postgresql+psycopg2://rag_user:<strong-url-encoded-password>@postgres:5432/rag_db

GEMINI_API_KEY=<production-gemini-key>
JINA_API_KEY=<production-jina-key>
REDIS__PASSWORD=<strong-redis-password>
```

`CLERK_JWKS_URL` must be the HTTPS JWKS URL for the Clerk instance used by the Vercel app. `CORS_ORIGINS` is a comma-separated allowlist of browser origins (origins only, no path); include each production Vercel custom domain that calls this API. `POSTGRES__DATABASE_URL` is the production Compose input; the override maps it to the backend's actual `POSTGRES_DATABASE_URL` setting. Keep `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN` consistent with the same database credentials.

The production override enables Redis authentication with `REDIS__PASSWORD` for both the Redis server and API client. The API, PostgreSQL, Redis, and OpenSearch published ports are loopback-only in `compose.prod.yml`.

Start the continuous services:

```bash
cd /home/ubuntu/ArxivPaperCurator
docker compose --env-file .env -f compose.yml -f compose.prod.yml up -d --build
curl -fsS http://127.0.0.1:8000/api/v1/health
```

The production override caps the OpenSearch JVM heap at 512 MiB, enables `restart: unless-stopped` for API/PostgreSQL/OpenSearch/Redis, and only binds host service ports to loopback. Airflow is placed under the `ingestion` profile with one webserver worker and parallelism two; the daily cron runs it only for the duration of a DAG test.

Manual one-shot ingestion:

```bash
docker compose --env-file .env -f compose.yml -f compose.prod.yml --profile ingestion run --rm --entrypoint /bin/bash airflow -lc 'airflow db migrate && airflow dags test arxiv_paper_ingestion "$(date -u +%Y-%m-%dT06:00:00+00:00)"'
```

View scheduled-run logs:

```bash
tail -f /home/ubuntu/airflow-daily.log
```

## 4. GitHub Actions deployment

Add these **GitHub repository Actions secrets** under **Settings → Secrets and variables → Actions**:

| Secret | Value |
|---|---|
| `EC2_HOST` | EC2 Elastic IP or SSH hostname |
| `EC2_USER` | `ubuntu` |
| `EC2_SSH_KEY` | Private SSH key matching the instance's authorized key |
| `EC2_PORT` | Optional SSH port; defaults to `22` |

The deploy job also requires the `ubuntu` user to run Docker and reload Caddy with `sudo` without an interactive password. Configure a narrowly scoped sudoers rule for `systemctl reload caddy` (and `systemctl restart caddy` if needed). The workflow at [`.github/workflows/deploy-ec2.yml`](../.github/workflows/deploy-ec2.yml) verifies Python compilation and the Clerk auth unit tests, then fetches `main`, rebuilds/recreates only `api`, reloads Caddy, and checks the local API health endpoint. Pushes that modify only `frontend/**` or Markdown do not trigger this workflow; Vercel handles frontend deployment.

## 5. Vercel frontend settings

Set these Vercel **Production** environment variables for the Next.js project:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `https://api-arxiv.example.com` |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | Publishable key for the same Clerk application as `CLERK_JWKS_URL` |
| `CLERK_SECRET_KEY` | Secret key for that Clerk application |

Add the Vercel production and preview origins that need API access to backend `CORS_ORIGINS`. Keep Clerk secret keys in Vercel's encrypted environment settings; only the publishable key is public.

## Operations and limitations

- Check services: `docker compose --env-file .env -f compose.yml -f compose.prod.yml ps`.
- Check API logs: `docker compose --env-file .env -f compose.yml -f compose.prod.yml logs --tail=200 api`.
- Check Caddy: `sudo systemctl status caddy` and `sudo journalctl -u caddy -n 100 --no-pager`.
- A `t3.medium` has limited memory for PDF parsing and model workloads. The 4 GB swap and 512 MiB OpenSearch heap reduce pressure but do not guarantee that unusually large PDFs fit in RAM. Monitor memory and disk usage.
- Back up PostgreSQL and OpenSearch named volumes and keep the EC2 Elastic IP associated across instance restarts.
