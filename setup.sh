#!/usr/bin/env bash
# One-time setup (safe to re-run): creates .venv, installs dependencies, creates .env.
# Never runs sudo; prints install hints for the system tools instead.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

# ---- find Python >= 3.11 ----
PYTHON=""
for candidate in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
if [[ -z "$PYTHON" ]]; then
  echo "error: Python 3.11 or newer is required." >&2
  case "$(uname -s)" in
    Darwin) echo "  install: brew install python@3.12" >&2 ;;
    *) echo "  install: sudo apt install python3 python3-venv   |   sudo pacman -S python" >&2 ;;
  esac
  exit 1
fi
echo "Using $($PYTHON --version) ($(command -v "$PYTHON"))"

# ---- virtualenv + dependencies ----
if [[ ! -x .venv/bin/python ]]; then
  "$PYTHON" -m venv .venv || {
    echo "error: could not create .venv (Debian/Ubuntu: sudo apt install python3-venv)" >&2
    exit 1
  }
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m host setup

# ---- system tools (hints only) ----
echo
echo "System tools to install yourself (skip what you already have):"
case "$(uname -s)" in
  Darwin)
    echo "  mosquitto   brew install mosquitto"
    echo "  tshark      brew install wireshark   (accept the ChmodBPF prompt)"
    echo "  typst       brew install typst"
    echo "  USB driver  CP210x / CH340 driver only if the board is not detected"
    ;;
  *)
    if [[ -r /etc/os-release ]] && grep -qiE 'arch|cachyos|manjaro' /etc/os-release; then
      echo "  mosquitto   sudo pacman -S mosquitto"
      echo "  tshark      sudo pacman -S wireshark-cli"
      echo "  typst       sudo pacman -S typst"
      echo "  groups      sudo usermod -aG uucp,wireshark \$USER   (then log out and in)"
    else
      echo "  mosquitto   sudo apt install mosquitto"
      echo "  tshark      sudo apt install tshark   (answer Yes to non-root capture)"
      echo "  typst       cargo install --locked typst-cli   (or your package manager)"
      echo "  groups      sudo usermod -aG dialout,wireshark \$USER   (then log out and in)"
    fi
    ;;
esac
echo
echo "Next: ./run.sh doctor"
