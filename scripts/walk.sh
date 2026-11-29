#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if command -v uv >/dev/null 2>&1; then
  uv_bin="$(command -v uv)"
elif [[ -x "${HOME}/.local/bin/uv" ]]; then
  uv_bin="${HOME}/.local/bin/uv"
else
  echo "uv not found" >&2
  exit 1
fi

exec "$uv_bin" run scripts/v2_rl_walk_mujoco.py --onnx_model_path BEST_WALK_ONNX_2.onnx
