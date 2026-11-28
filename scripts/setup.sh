#!/usr/bin/env bash
set -euo pipefail

minimal=false
skip_lfs=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --minimal) minimal=true ;;
    --skip-lfs) skip_lfs=true ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if [[ "$skip_lfs" == false ]]; then
  git lfs install --local
  git lfs pull
fi

python_bin="${PYTHON_BIN:-python3.11}"
if [[ "$minimal" == true ]]; then
  venv=".venv-minimal"
  package="pipeline_minimal"
  preflight_option="--minimal"
else
  venv=".venv"
  package="pipeline"
  preflight_option=""
fi

"$python_bin" -m venv "$venv"
"$venv/bin/python" -m pip install --upgrade pip
if ! command -v nvidia-smi >/dev/null 2>&1; then
  echo "This project requires an NVIDIA GPU and driver (nvidia-smi was not found)." >&2
  exit 1
fi
"$venv/bin/python" -m pip install -r requirements.txt
"$venv/bin/python" -m pip install -e "$package"
preflight_args=()
[[ -n "$preflight_option" ]] && preflight_args+=("$preflight_option")
"$venv/bin/python" scripts/preflight.py "${preflight_args[@]}"

echo "Setup completed: $venv (PyTorch 2.6.0, CUDA 12.4)"

