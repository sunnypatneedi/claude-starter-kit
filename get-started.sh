#!/bin/bash
# Get Started for Loops with Receipts.
# Installs loop mode and turns it on. Shows the plan and asks for a yes.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/scripts/loops_mode.py" integrate "$@"
