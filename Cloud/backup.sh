#!/usr/bin/env bash
# =============================================================================
# Platinum Digital FTE - Daily Backup Script
# - PostgreSQL dump (Odoo database)
# - Vault tarball
# - 30-day retention
# - Optional upload to S3 / GCS
# =============================================================================

set -euo pipefail

# -- Configuration -----------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKUP_DIR="${BACKUP_BASE_DIR:-/opt/platinum-backups}"
RETENTION_DAYS=30
DATE_TAG="$(date +%Y%m%d-%H%M%S)"

# Load environment variables
if [ -f "${SCRIPT_DIR}/.env.cloud" ]; then
    # shellcheck disable=SC1091
    set -a; source "${SCRIPT_DIR}/.env.cloud"; set +a
fi

POSTGRES_USER="${POSTGRES_USER:-odoo}"
POSTGRES_DB="${POSTGRES_DB:-odoo}"
VAULT_PATH="${SCRIPT_DIR}/vault"

# -- Helpers -----------------------------------------------------------------
info()  { echo "[$(date '+%Y-%m-%d %H:%M:%S')] INFO  $*"; }
ok()    { echo "[$(date '+%Y-%m-%d %H:%M:%S')] OK    $*"; }
err()   { echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR $*" >&2; }

# -- Create backup directory -------------------------------------------------
mkdir -p "${BACKUP_DIR}"

# =============================================================================
# 1. PostgreSQL backup
# =============================================================================
info "Starting PostgreSQL backup..."
PG_BACKUP_FILE="${BACKUP_DIR}/pg_${POSTGRES_DB}_${DATE_TAG}.sql.gz"

docker exec platinum-postgres pg_dump \
    -U "${POSTGRES_USER}" \
    "${POSTGRES_DB}" \
    | gzip > "${PG_BACKUP_FILE}"

if [ -s "${PG_BACKUP_FILE}" ]; then
    ok "PostgreSQL backup: ${PG_BACKUP_FILE} ($(du -h "${PG_BACKUP_FILE}" | cut -f1))"
else
    err "PostgreSQL backup appears empty!"
    rm -f "${PG_BACKUP_FILE}"
fi

# =============================================================================
# 2. Vault backup
# =============================================================================
info "Starting vault backup..."
VAULT_BACKUP_FILE="${BACKUP_DIR}/vault_${DATE_TAG}.tar.gz"

if [ -d "${VAULT_PATH}" ]; then
    tar -czf "${VAULT_BACKUP_FILE}" -C "$(dirname "${VAULT_PATH}")" "$(basename "${VAULT_PATH}")"
    ok "Vault backup: ${VAULT_BACKUP_FILE} ($(du -h "${VAULT_BACKUP_FILE}" | cut -f1))"
else
    info "Vault directory not found at ${VAULT_PATH} - skipping."
fi

# =============================================================================
# 3. Retention - delete backups older than 30 days
# =============================================================================
info "Enforcing ${RETENTION_DAYS}-day retention policy..."
DELETED=$(find "${BACKUP_DIR}" -name "pg_*.sql.gz" -o -name "vault_*.tar.gz" | \
    while read -r f; do
        if [ "$(find "$f" -mtime +${RETENTION_DAYS} 2>/dev/null)" ]; then
            rm -f "$f" && echo "$f"
        fi
    done | wc -l)
ok "Deleted ${DELETED} expired backup(s)."

# =============================================================================
# 4. Optional upload to cloud storage (S3 / GCS)
# =============================================================================
if [ -n "${BACKUP_S3_BUCKET:-}" ]; then
    info "Uploading backups to S3: ${BACKUP_S3_BUCKET}..."
    aws s3 cp "${PG_BACKUP_FILE}" "s3://${BACKUP_S3_BUCKET}/postgres/" --quiet 2>/dev/null && \
        ok "PostgreSQL backup uploaded to S3." || err "S3 upload of PostgreSQL backup failed."
    if [ -f "${VAULT_BACKUP_FILE}" ]; then
        aws s3 cp "${VAULT_BACKUP_FILE}" "s3://${BACKUP_S3_BUCKET}/vault/" --quiet 2>/dev/null && \
            ok "Vault backup uploaded to S3." || err "S3 upload of vault backup failed."
    fi
elif [ -n "${BACKUP_GCS_BUCKET:-}" ]; then
    info "Uploading backups to GCS: ${BACKUP_GCS_BUCKET}..."
    gsutil -q cp "${PG_BACKUP_FILE}" "gs://${BACKUP_GCS_BUCKET}/postgres/" 2>/dev/null && \
        ok "PostgreSQL backup uploaded to GCS." || err "GCS upload of PostgreSQL backup failed."
    if [ -f "${VAULT_BACKUP_FILE}" ]; then
        gsutil -q cp "${VAULT_BACKUP_FILE}" "gs://${BACKUP_GCS_BUCKET}/vault/" 2>/dev/null && \
            ok "Vault backup uploaded to GCS." || err "GCS upload of vault backup failed."
    fi
else
    info "No cloud storage bucket configured - backups stored locally only."
fi

# =============================================================================
# 5. Health check after backup
# =============================================================================
info "Running post-backup health check..."
if docker exec platinum-cloud-agent python health_check.py --once >/dev/null 2>&1; then
    ok "Health check passed."
else
    err "Health check FAILED after backup - investigate immediately."
fi

# =============================================================================
# Summary
# =============================================================================
echo ""
info "Backup complete. Files in ${BACKUP_DIR}:"
ls -lh "${BACKUP_DIR}"/*.{sql.gz,tar.gz} 2>/dev/null || info "(no backup files found)"
echo ""
