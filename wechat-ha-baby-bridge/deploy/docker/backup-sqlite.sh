#!/bin/sh
set -eu
DATABASE_PATH=${1:?sqlite database path required}
BACKUP_DIR=${2:?backup directory required}
mkdir -p "$BACKUP_DIR"
timestamp=$(date +%Y%m%dT%H%M%S)
sqlite3 "$DATABASE_PATH" ".backup '$BACKUP_DIR/bridge-$timestamp.sqlite'"
find "$BACKUP_DIR" -name 'bridge-*.sqlite' -mtime +14 -delete
