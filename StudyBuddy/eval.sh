#!/bin/bash
# Study Buddy - offline evaluation harness launcher.
#
#   ./eval.sh --mock      quick plumbing check, ~10 seconds, no Ollama needed
#   ./eval.sh             full A/B run: 8 personas x 2 conditions x legacy/new (~30-60 min)
#   ./eval.sh --pipeline new    quick check of only the new prompts
#
# Any extra arguments are passed to prompt_eval.py unchanged.
# First use creates a private Python environment (.venv) inside this folder;
# it is one-time and needs internet.
set -e
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ] || ! "$PY" -c "import requests" >/dev/null 2>&1; then
    echo "First run: setting up the private Python environment (one time, a few minutes)..."
    python3 -m venv .venv
    .venv/bin/pip install --quiet --upgrade pip
    .venv/bin/pip install --quiet -r requirements.txt
fi

# A friendly Ollama check (skipped for --mock or a custom --url).
SKIP_CHECK=0
for a in "$@"; do
    case "$a" in
        --mock|--url|--url=*) SKIP_CHECK=1 ;;
    esac
done
if [ "$SKIP_CHECK" -eq 0 ]; then
    if ! curl -s --max-time 3 http://localhost:11434/ >/dev/null 2>&1; then
        echo "Ollama is not running. Start it (the llama menu-bar icon), then run ./eval.sh again."
        echo "For the quick check without Ollama, use:  ./eval.sh --mock"
        exit 1
    fi
fi

exec "$PY" prompt_eval.py "$@"
