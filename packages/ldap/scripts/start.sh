#!/usr/bin/env bash
# Start a local OpenLDAP server for development.
# Requires: brew install openldap
#
# Usage:  ./infra/ldap/start.sh
# Binds on ldap://localhost:3890 (no root needed — unprivileged port).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_DIR="/tmp/analytics-agent-ldap"
PORT="${LDAP_PORT:-3890}"
ROOT_DN="CN=admin,DC=hc,DC=com"
ROOT_PW="secret"
LDAP_URL="ldap://localhost:${PORT}"

# ── Locate slapd ─────────────────────────────────────────────────────────────
SLAPD=""
for candidate in \
    "$(command -v slapd 2>/dev/null || true)" \
    /opt/homebrew/opt/openldap/libexec/slapd \
    /usr/local/opt/openldap/libexec/slapd; do
    if [ -x "$candidate" ]; then
        SLAPD="$candidate"
        break
    fi
done
[ -n "$SLAPD" ] || { echo "slapd not found. Install openldap first: brew install openldap" >&2; exit 1; }

# ── Locate ldapadd ───────────────────────────────────────────────────────────
LDAPADD=""
for candidate in \
    "$(command -v ldapadd 2>/dev/null || true)" \
    /opt/homebrew/opt/openldap/bin/ldapadd \
    /usr/local/opt/openldap/bin/ldapadd; do
    if [ -x "$candidate" ]; then
        LDAPADD="$candidate"
        break
    fi
done
[ -n "$LDAPADD" ] || { echo "ldapadd not found. Install openldap first: brew install openldap" >&2; exit 1; }

# ── Locate schema directory ───────────────────────────────────────────────────
SCHEMA_DIR=""
for candidate in \
    /opt/homebrew/etc/openldap/schema \
    /usr/local/etc/openldap/schema; do
    if [ -f "$candidate/core.schema" ]; then
        SCHEMA_DIR="$candidate"
        break
    fi
done
[ -n "$SCHEMA_DIR" ] || { echo "OpenLDAP schema directory not found. Install openldap first: brew install openldap" >&2; exit 1; }

# ── Stop any running instance ─────────────────────────────────────────────────
PID_FILE="$RUN_DIR/slapd.pid"
if [ -f "$PID_FILE" ]; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    sleep 0.5
fi
rm -rf "$RUN_DIR"
mkdir -p "$RUN_DIR/data"

# ── Write slapd.conf with resolved paths ─────────────────────────────────────
cat > "$RUN_DIR/slapd.conf" << EOF
include ${SCHEMA_DIR}/core.schema
include ${SCHEMA_DIR}/cosine.schema
include ${SCHEMA_DIR}/inetorgperson.schema

loglevel 0
pidfile  ${RUN_DIR}/slapd.pid
argsfile ${RUN_DIR}/slapd.args

database  mdb
suffix    "DC=hc,DC=com"
rootdn    "${ROOT_DN}"
rootpw    ${ROOT_PW}
directory ${RUN_DIR}/data
maxsize   1073741824
EOF

# ── Start slapd (daemonises; PID written to pidfile) ─────────────────────────
# ulimit -n is required on macOS — getdtablesize() returns -1 otherwise,
# causing slapd to overflow a size_t and crash on startup.
ulimit -n 4096
"$SLAPD" -f "$RUN_DIR/slapd.conf" -h "$LDAP_URL"
sleep 1

# ── Seed entries ─────────────────────────────────────────────────────────────
"$LDAPADD" -x -H "$LDAP_URL" -D "$ROOT_DN" -w "$ROOT_PW" \
    -f "$SCRIPT_DIR/seed.ldif"

echo ""
echo "LDAP server running on $LDAP_URL"
echo "  rootdn : $ROOT_DN"
echo "  rootpw : $ROOT_PW"
echo ""
echo "Seeded users (uid / password):"
echo "  123456 / 1234   (title: user)"
echo "  admin  / admin  (title: admin)"
