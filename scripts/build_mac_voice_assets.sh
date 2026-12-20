#!/usr/bin/env bash
# Build optional Mac speech resources without weights or credentials.
set -euo pipefail
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-14.0}"
[[ "$(uname -s)" == Darwin ]] || { echo 'Mac voice assets require macOS.' >&2; exit 2; }
repo="$(cd "$(dirname "$0")/.." && pwd)"
assets="${1:-$repo/src/pytrain_ui/voice_assets/$(uname -m)}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$assets"
git init -q "$work/whisper"
git -C "$work/whisper" fetch --depth 1 https://github.com/ggml-org/whisper.cpp.git 96ec4d9823e9d0211944172da35f9f29134af990
git -C "$work/whisper" checkout -q FETCH_HEAD
bash "$repo/scripts/build-whisper-metal.sh" "$work/whisper" "$assets/whisper-metal"
bash "$repo/scripts/build-mac-voice-launcher.sh" "$assets/PyCabVoice.app"
cp "$repo/scripts/railway-vocabulary.txt" "$assets/railway-vocabulary.txt"
python3 "$repo/scripts/seal_mac_voice_assets.py" "$assets"
