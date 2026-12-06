#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY_URL="https://github.com/kshitijkumrawat20/ArxivPaperCurator.git"
REPOSITORY_DIR="/home/ubuntu/ArxivPaperCurator"
CRON_MARKER="# BEGIN arxiv-paper-curator daily ingestion"
CRON_END_MARKER="# END arxiv-paper-curator daily ingestion"
CRON_LOG="/home/ubuntu/airflow-daily.log"

if [[ "${EUID}" -ne 0 ]]; then
	echo "Run this bootstrap script with sudo/root." >&2
	exit 1
fi

if [[ ! -r /etc/os-release ]]; then
	echo "Cannot determine the operating system." >&2
	exit 1
fi
# shellcheck disable=SC1091
source /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
	echo "This script supports Ubuntu 24.04 only." >&2
	exit 1
fi

if ! swapon --noheadings --show=NAME | grep -Fxq /swapfile; then
	if [[ ! -f /swapfile ]]; then
		if ! fallocate -l 4G /swapfile; then
			dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
		fi
	fi
	chmod 600 /swapfile
	mkswap /swapfile
	swapon /swapfile
fi
if ! grep -Eq '^[[:space:]]*/swapfile[[:space:]]' /etc/fstab; then
	printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
fi

apt-get update
apt-get install -y ca-certificates curl gnupg git cron debian-archive-keyring debian-keyring

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
	| gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu %s stable\n' \
	"$(dpkg --print-architecture)" "${VERSION_CODENAME}" \
	> /etc/apt/sources.list.d/docker.list

curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
	| gpg --dearmor --yes -o /etc/apt/keyrings/caddy-stable-archive-keyring.gpg
chmod a+r /etc/apt/keyrings/caddy-stable-archive-keyring.gpg
printf 'deb [signed-by=/etc/apt/keyrings/caddy-stable-archive-keyring.gpg] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main\n' \
	> /etc/apt/sources.list.d/caddy-stable.list

apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin caddy
systemctl enable --now docker
systemctl enable --now cron
systemctl enable caddy
usermod -aG docker ubuntu

if [[ ! -d "${REPOSITORY_DIR}/.git" ]]; then
	git clone "${REPOSITORY_URL}" "${REPOSITORY_DIR}"
fi
chown -R ubuntu:ubuntu "${REPOSITORY_DIR}"

install -d -o root -g caddy -m 0750 /etc/caddy
install -o root -g caddy -m 0640 "${REPOSITORY_DIR}/deploy/Caddyfile" /etc/caddy/Caddyfile
install -d -o root -g root -m 0755 /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/override.conf <<'EOF'
[Service]
EnvironmentFile=/etc/caddy/caddy.env
EOF
if [[ ! -f /etc/caddy/caddy.env ]]; then
	cat > /etc/caddy/caddy.env <<'EOF'
API_DOMAIN=api-arxiv.example.com
EOF
	chown root:caddy /etc/caddy/caddy.env
	chmod 0640 /etc/caddy/caddy.env
	echo "Set API_DOMAIN in /etc/caddy/caddy.env to your public API hostname before starting Caddy." >&2
fi
systemctl daemon-reload

touch "${CRON_LOG}"
chown ubuntu:ubuntu "${CRON_LOG}"
chmod 0640 "${CRON_LOG}"
CURRENT_CRONTAB="$(mktemp)"
UPDATED_CRONTAB="$(mktemp)"
trap 'rm -f "${CURRENT_CRONTAB}" "${UPDATED_CRONTAB}"' EXIT
crontab -u ubuntu -l > "${CURRENT_CRONTAB}" 2>/dev/null || true
awk -v start="${CRON_MARKER}" -v end="${CRON_END_MARKER}" '
	$0 == start { skip = 1; next }
	$0 == end { skip = 0; next }
	!skip { print }
' "${CURRENT_CRONTAB}" > "${UPDATED_CRONTAB}"
{
	cat "${UPDATED_CRONTAB}"
	printf '%s\n' "${CRON_MARKER}"
	printf '%s\n' 'CRON_TZ=UTC'
	printf '%s\n' '0 6 * * * cd /home/ubuntu/ArxivPaperCurator && docker compose -f compose.yml -f compose.prod.yml --profile ingestion run --rm --entrypoint /bin/bash airflow -lc '\''airflow db migrate && airflow dags test arxiv_paper_ingestion "$(date -u +\%Y-\%m-\%dT06:00:00+00:00)"'\'' >> /home/ubuntu/airflow-daily.log 2>&1'
	printf '%s\n' "${CRON_END_MARKER}"
} > "${CURRENT_CRONTAB}"
crontab -u ubuntu "${CURRENT_CRONTAB}"

echo "Bootstrap complete. Configure /home/ubuntu/ArxivPaperCurator/.env and /etc/caddy/caddy.env, then run: sudo systemctl restart caddy"
