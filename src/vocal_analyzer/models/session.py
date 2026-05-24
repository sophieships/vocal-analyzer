"""Schema version marker for stored analysis sessions (history.json)."""

# Bumped when the on-disk shape of history.json rows changes in a way that
# requires migration. Reads hard-fail on any other version; run
# `vocal-analyzer migrate` to upgrade local developer data.
SCHEMA_VERSION = "2"
