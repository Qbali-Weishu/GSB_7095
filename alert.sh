#!/bin/bash

echo "=============================================="
echo "[ALERT SCRIPT TRIGGERED]"
echo "=============================================="
echo "Event Type: $MONITOR_EVENT_TYPE"
echo "File Path: $MONITOR_FILEPATH"
echo "Timestamp: $MONITOR_TIMESTAMP"
echo "Hash Algorithm: $MONITOR_HASH_ALGORITHM"
echo "Old Hash: $MONITOR_OLD_HASH"
echo "New Hash: $MONITOR_NEW_HASH"
echo ""
echo "JSON Data: $1"
echo "=============================================="
