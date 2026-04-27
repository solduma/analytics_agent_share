#!/usr/bin/env bash
PID_FILE="/tmp/analytics-agent-ldap/slapd.pid"
if [ -f "$PID_FILE" ]; then
    kill "$(cat "$PID_FILE")" 2>/dev/null && echo "LDAP server stopped." || echo "Process already gone."
    rm -f "$PID_FILE"
else
    echo "LDAP server is not running (no PID file found)."
fi
