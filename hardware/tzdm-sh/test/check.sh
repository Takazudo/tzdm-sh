#!/usr/bin/env bash
# Board checks that need KiCad 10.0.9. PYTHON must import pcbnew, numpy and trimesh.
set -euo pipefail
"${PYTHON:-/usr/bin/python3}" "$(dirname "$0")/board.py"
