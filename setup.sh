#!/bin/zsh
# Install what tastecut needs on a Mac with Apple Silicon, or only check it with --check.
# Installs with Homebrew: ffmpeg, node, whisper-cpp, python. Then numpy, and the speech models in ~/.cache/whisper-models.
# Never touches your footage. Safe to run again: what is already there is kept.
set -u

MODELS_DIR="$HOME/.cache/whisper-models"
HF="https://huggingface.co/ggerganov/whisper.cpp/resolve/main"
WHISPER_MODEL="ggml-large-v3-turbo.bin"
VAD_MODEL="ggml-silero-v5.1.2.bin"
VAD_URL="https://huggingface.co/ggml-org/whisper-vad/resolve/main/$VAD_MODEL"
MIN_PYTHON_MINOR=12
MIN_NODE_MAJOR=20
CHECK_ONLY=0
[[ ${1:-} == "--check" ]] && CHECK_ONLY=1
missing=0

ok()   { print -P "  %F{green}ok%f    $1"; }
miss() { print -P "  %F{yellow}miss%f  $1"; missing=$((missing + 1)); }
opt()  { print -P "  %F{cyan}opt%f   $1"; }

python_ok() {
  command -v python3 >/dev/null || return 1
  python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_PYTHON_MINOR) else 1)"
}

node_ok() {
  command -v node >/dev/null || return 1
  [[ $(node -p 'process.versions.node.split(".")[0]') -ge $MIN_NODE_MAJOR ]]
}

check_all() {
  missing=0
  print "Checking tastecut requirements"
  [[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] && ok "macOS on Apple Silicon" || miss "macOS on Apple Silicon (other systems are untested)"
  command -v brew >/dev/null && ok "Homebrew" || miss "Homebrew: https://brew.sh"
  command -v ffmpeg >/dev/null && ok "ffmpeg" || miss "ffmpeg"
  node_ok && ok "Node $(node -v)" || miss "Node $MIN_NODE_MAJOR or newer"
  python_ok && ok "Python $(python3 -V | cut -d' ' -f2)" || miss "Python 3.$MIN_PYTHON_MINOR or newer"
  python3 -I -c "import numpy" 2>/dev/null && ok "numpy (opening check, crop proposals)" || opt "numpy: optional, for the opening check and crop proposals"
  python3 -I -c "import cv2" 2>/dev/null && ok "OpenCV (stability analysis)" || opt "OpenCV: optional, for the stability analysis of handheld shots"
  command -v whisper-cli >/dev/null && command -v whisper-vad-speech-segments >/dev/null && ok "whisper.cpp (whisper-cli, speech detection)" || miss "whisper.cpp"
  [[ -s "$MODELS_DIR/$WHISPER_MODEL" ]] && ok "speech model $WHISPER_MODEL" || miss "speech model $WHISPER_MODEL in $MODELS_DIR"
  [[ -s "$MODELS_DIR/$VAD_MODEL" ]] && ok "speech detection model $VAD_MODEL" || miss "speech detection model $VAD_MODEL"
  command -v claude >/dev/null && ok "Claude Code" || miss "Claude Code: https://claude.com/claude-code"
}

download() {  # url, destination: resumable, written to a temporary name first
  [[ -s $2 ]] && return 0
  print "Downloading $(basename "$2")"
  curl -L --fail --continue-at - -o "$2.part" "$1" && mv "$2.part" "$2"
}

install_all() {
  if ! command -v brew >/dev/null; then
    print "Homebrew is required first: https://brew.sh"; exit 1
  fi
  local formulas=()
  command -v ffmpeg >/dev/null || formulas+=(ffmpeg)
  node_ok || formulas+=(node)
  python_ok || formulas+=(python)
  command -v whisper-vad-speech-segments >/dev/null || formulas+=(whisper-cpp)
  (( ${#formulas} )) && brew install "${formulas[@]}"
  # Optional maths libraries, installed where `python3 -I` finds them (it ignores --user installs)
  python3 -I -c "import numpy, cv2" 2>/dev/null || python3 -m pip install --quiet --break-system-packages numpy opencv-python-headless \
    || print "Optional numpy/OpenCV not installed: the tools still work, without the opening and stability checks."
  mkdir -p "$MODELS_DIR"
  download "$HF/$WHISPER_MODEL" "$MODELS_DIR/$WHISPER_MODEL" || { print "Model download failed: run ./setup.sh again"; exit 1; }
  download "$VAD_URL" "$MODELS_DIR/$VAD_MODEL" || { print "Model download failed: run ./setup.sh again"; exit 1; }
  print "Fetching HyperFrames (first run only)"
  npx --yes "hyperframes@$(cat tools/templates/hyperframes-version.txt)" --version >/dev/null || print "HyperFrames will be fetched on the first render."
}

cd "${0:A:h}"
check_all
if (( CHECK_ONLY )); then
  (( missing )) && { print "\n$missing missing: run ./setup.sh"; exit 1; }
  print "\nReady. Open Claude Code here (claude) and type: /first-video <folder of footage>"; exit 0
fi
(( missing )) && install_all && check_all
(( missing )) && { print "\nStill missing: $missing (see above)."; exit 1; }
print "\nReady. Open Claude Code here (claude) and type: /first-video <folder of footage>"
