#!/usr/bin/env bash
# Start Study Buddy (Mac / Linux).
#   First run : offers to install Python and Ollama if missing (Ubuntu/Debian, Fedora, Arch,
#               openSUSE, and Mac with Homebrew),
#               creates the virtual environment (.venv), installs requirements.txt,
#               downloads the model if needed, then opens the app.
#   Later runs: skips the steps that are already done and just opens the app.
# Usage: ./run.sh        (once before: chmod +x run.sh)
set -e
cd "$(dirname "$0")"   # always work in the chatbot folder, wherever the script is started from

VENV=".venv"
OLLAMA="http://localhost:11434"

# Ask before installing anything system-wide (these steps need your password).
ask() {
    read -r -p "$1 [Y/n] " reply
    [ -z "$reply" ] || [ "$reply" = "y" ] || [ "$reply" = "Y" ]
}
# Find this computer's package manager, to install Python and curl if they are missing.
OS="$(uname)"
if [ "$OS" = "Darwin" ]; then
    command -v brew >/dev/null 2>&1 && PM="brew" || PM=""
elif command -v apt-get >/dev/null 2>&1; then PM="apt"       # Ubuntu, Debian, Mint, Pop!_OS
elif command -v dnf >/dev/null 2>&1;     then PM="dnf"       # Fedora, RHEL, Rocky
elif command -v pacman >/dev/null 2>&1;  then PM="pacman"    # Arch, Manjaro, EndeavourOS
elif command -v zypper >/dev/null 2>&1;  then PM="zypper"    # openSUSE
else PM=""
fi

install_python() {
    case "$PM" in
        apt)    sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip curl ;;
        dnf)    sudo dnf install -y python3 python3-pip curl ;;
        pacman) sudo pacman -S --needed --noconfirm python python-pip curl ;;
        zypper) sudo zypper install -y python3 python3-pip curl ;;
        brew)   brew install python ;;
    esac
}

# 1. Python 3 with venv and curl (on Ubuntu/Debian, venv is a separate package and often missing)
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c "import venv, ensurepip" >/dev/null 2>&1 \
        || ! command -v curl >/dev/null 2>&1; then
    if [ -n "$PM" ] && ask "Python 3 (with venv) or curl is missing. Install it now with $PM?"; then
        install_python
    else
        echo "Please install Python 3 (with venv) and curl first:"
        echo "  Ubuntu/Debian: sudo apt install python3 python3-venv python3-pip curl"
        echo "  Fedora:        sudo dnf install python3 python3-pip curl"
        echo "  Arch:          sudo pacman -S python python-pip curl"
        echo "  Mac:           https://www.python.org/downloads/  (or: brew install python)"
        exit 1
    fi
fi

# 2. Virtual environment (only if it does not exist yet)
if [ ! -x "$VENV/bin/python" ]; then
    echo "Creating the virtual environment in $VENV ..."
    python3 -m venv "$VENV"
fi
PY="$VENV/bin/python"

# 3. Requirements (only on the first run, or when requirements.txt has changed since the last install)
STAMP="$VENV/.requirements.sha256"
WANT=$("$PY" -c "import hashlib; print(hashlib.sha256(open('requirements.txt','rb').read()).hexdigest())")
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$WANT" ]; then
    echo "Installing requirements ..."
    "$PY" -m pip install --quiet --upgrade pip
    "$PY" -m pip install -r requirements.txt
    echo "$WANT" > "$STAMP"
fi

# 4. Ollama: installed, running, and the model downloaded
if ! command -v ollama >/dev/null 2>&1; then
    if [ "$OS" = "Linux" ] && ask "Ollama is not installed. Install it now (official installer from ollama.com)?"; then
        curl -fsSL https://ollama.com/install.sh | sh       # works on all Linux versions
    elif [ "$PM" = "brew" ] && ask "Ollama is not installed. Install it now with Homebrew?"; then
        brew install ollama
    else
        echo "Ollama is not installed. Get it from https://ollama.com/download and run this again."
        echo "  Linux: curl -fsSL https://ollama.com/install.sh | sh"
        echo "  Mac:   download the Ollama app from the link above (or: brew install ollama)"
        exit 1
    fi
fi
if ! curl -s "$OLLAMA/api/tags" >/dev/null 2>&1; then
    echo "Starting Ollama ..."
    (ollama serve >/dev/null 2>&1 &)
    for _ in $(seq 1 20); do
        curl -s "$OLLAMA/api/tags" >/dev/null 2>&1 && break
        sleep 1
    done
    if ! curl -s "$OLLAMA/api/tags" >/dev/null 2>&1; then
        echo "Ollama did not start. Open the Ollama app (or run 'ollama serve' in another terminal) and try again."
        exit 1
    fi
fi
MODEL=$("$PY" -c "import re; print(re.search(r'^MODEL = \"([^\"]+)\"', open('app.py').read(), re.M).group(1))")
if ! ollama list | awk 'NR>1 {print $1}' | grep -qx "$MODEL"; then
    echo "Downloading the model $MODEL (about 5 GB, only the first time) ..."
    ollama pull "$MODEL"
fi

# 5. Launch
echo "Starting Study Buddy. It opens in your browser; press Ctrl+C here to stop it."
exec "$PY" -m streamlit run app.py "$@"
