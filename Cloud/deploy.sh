#!/usr/bin/env bash
# =============================================================================
# Platinum Digital FTE - Cloud Deployment Script
# Usage: bash deploy.sh [--domain example.com] [--skip-ssl]
# =============================================================================

set -euo pipefail

# -- Defaults ----------------------------------------------------------------
DOMAIN=""
SKIP_SSL=false
DEPLOY_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKUP_DIR="/opt/platinum-backups"

# -- Parse arguments ---------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --domain)   DOMAIN="$2"; shift 2 ;;
        --skip-ssl) SKIP_SSL=true; shift ;;
        *)          echo "Unknown option: $1"; exit 1 ;;
    esac
done

# -- Helpers -----------------------------------------------------------------
info()  { echo -e "\033[1;34m[INFO]\033[0m  $*"; }
ok()    { echo -e "\033[1;32m[OK]\033[0m    $*"; }
err()   { echo -e "\033[1;31m[ERROR]\033[0m $*" >&2; }
fail()  { err "$@"; exit 1; }

# =============================================================================
# 1. Check prerequisites
# =============================================================================
info "Checking prerequisites..."

for cmd in docker git; do
    command -v "$cmd" >/dev/null 2>&1 || fail "'$cmd' is not installed."
done

# Accept both docker compose (plugin) and docker-compose (standalone)
if docker compose version >/dev/null 2>&1; then
    DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    DC="docker-compose"
else
    fail "Neither 'docker compose' plugin nor 'docker-compose' found."
fi

ok "Prerequisites satisfied (docker, ${DC}, git)."

# =============================================================================
# 2. Clone / update vault repository
# =============================================================================
info "Setting up vault repository..."

if [ -f "${DEPLOY_DIR}/.env.cloud" ]; then
    # shellcheck disable=SC1091
    source "${DEPLOY_DIR}/.env.cloud"
fi

VAULT_REMOTE="${VAULT_REMOTE:-}"
VAULT_LOCAL="${DEPLOY_DIR}/vault"

if [ -n "$VAULT_REMOTE" ]; then
    if [ -d "$VAULT_LOCAL/.git" ]; then
        info "Vault repo exists - pulling latest..."
        git -C "$VAULT_LOCAL" pull --ff-only || true
    else
        info "Cloning vault repo..."
        git clone "$VAULT_REMOTE" "$VAULT_LOCAL"
    fi
    ok "Vault repository ready at ${VAULT_LOCAL}."
else
    info "VAULT_REMOTE not set - skipping vault clone (set it in .env.cloud)."
    mkdir -p "$VAULT_LOCAL"
fi

# =============================================================================
# 3. Create .env.cloud from template if missing
# =============================================================================
if [ ! -f "${DEPLOY_DIR}/.env.cloud" ]; then
    info "Creating .env.cloud from template..."
    cp "${DEPLOY_DIR}/.env.cloud.template" "${DEPLOY_DIR}/.env.cloud"
    ok "Created .env.cloud - EDIT IT with real values before proceeding."
    echo "    -> ${DEPLOY_DIR}/.env.cloud"
    echo ""
    read -rp "Press Enter after you have edited .env.cloud (or Ctrl-C to abort)..."
fi

# =============================================================================
# 4. Create required directories
# =============================================================================
info "Creating directories..."
mkdir -p "${DEPLOY_DIR}/logs"
mkdir -p "${DEPLOY_DIR}/odoo-addons"
mkdir -p "${DEPLOY_DIR}/certbot-webroot"
mkdir -p "${BACKUP_DIR}"
ok "Directories ready."

# =============================================================================
# 5. Build and start containers
# =============================================================================
info "Building and starting containers..."
$DC -f "${DEPLOY_DIR}/docker-compose.yml" build
$DC -f "${DEPLOY_DIR}/docker-compose.yml" up -d
ok "Containers are running."

# =============================================================================
# 6. SSL with Certbot (optional)
# =============================================================================
if [ "$SKIP_SSL" = false ] && [ -n "$DOMAIN" ]; then
    info "Setting up SSL certificate for ${DOMAIN}..."

    # Install certbot if not present
    if ! command -v certbot >/dev/null 2>&1; then
        info "Installing certbot..."
        apt-get update -qq && apt-get install -y -qq certbot
    fi

    certbot certonly \
        --webroot \
        --webroot-path "${DEPLOY_DIR}/certbot-webroot" \
        --agree-tos \
        --no-eff-email \
        --email "admin@${DOMAIN}" \
        -d "${DOMAIN}" \
        --cert-name platinum

    # Copy certs into the ssl-certs volume
    docker cp /etc/letsencrypt platinum-nginx:/etc/letsencrypt 2>/dev/null || true

    # Reload nginx to pick up the new certs
    docker exec platinum-nginx nginx -s reload

    ok "SSL certificate issued for ${DOMAIN}."

    # -------------------------------------------------------------------------
    # Auto-renewal cron
    # -------------------------------------------------------------------------
    info "Setting up SSL auto-renewal cron..."
    CRON_LINE="0 3 * * * certbot renew --quiet --webroot --webroot-path ${DEPLOY_DIR}/certbot-webroot && docker exec platinum-nginx nginx -s reload"
    ( crontab -l 2>/dev/null | grep -v "certbot renew.*platinum"; echo "$CRON_LINE" ) | crontab -
    ok "Certbot auto-renewal cron installed (daily at 03:00)."
else
    info "Skipping SSL setup (use --domain yourdomain.com to enable)."
fi

# =============================================================================
# 7. Configure daily backups
# =============================================================================
info "Setting up daily backup cron..."

BACKUP_CRON="0 4 * * * bash ${DEPLOY_DIR}/backup.sh >> ${DEPLOY_DIR}/logs/backup.log 2>&1"
( crontab -l 2>/dev/null | grep -v "backup.sh"; echo "$BACKUP_CRON" ) | crontab -
ok "Daily backup cron installed (04:00 UTC)."

# =============================================================================
# 8. Print status
# =============================================================================
echo ""
echo "============================================================"
echo "  Platinum Digital FTE - Cloud Deployment Complete"
echo "============================================================"
echo ""
$DC -f "${DEPLOY_DIR}/docker-compose.yml" ps
echo ""
info "Useful commands:"
echo "    Logs:       $DC -f ${DEPLOY_DIR}/docker-compose.yml logs -f"
echo "    Stop:       $DC -f ${DEPLOY_DIR}/docker-compose.yml down"
echo "    Restart:    $DC -f ${DEPLOY_DIR}/docker-compose.yml restart"
echo "    PM2 status: docker exec platinum-cloud-agent pm2 status"
echo "    Backup now: bash ${DEPLOY_DIR}/backup.sh"
echo ""
if [ -n "$DOMAIN" ]; then
    ok "Odoo available at https://${DOMAIN}"
else
    ok "Odoo available at http://localhost:8069"
fi
ok "Deployment finished."
