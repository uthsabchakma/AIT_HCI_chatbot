#!/bin/bash
# Study Buddy - participant session launcher.
#
#   ./app.sh    starts the chatbot app; Streamlit opens http://localhost:8501
#               in your browser automatically.
#
# Needs Ollama running (the llama menu-bar icon) with llama3.1:8b pulled.
# First use creates a private Python environment (.venv) inside this folder;
# it is one-time and needs internet. Stop the app with Ctrl+C.
set -e
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ] || ! "$PY" -c "import requests, streamlit" >/dev/null 2>&1; then
    echo "First run: setting up the private Python environment (one time, a few minutes)..."
    python3 -m venv .venv
    .venv/bin/pip install --quiet --upgrade pip
    .venv/bin/pip install --quiet -r requirements.txt
fi

if ! curl -s --max-time 3 http://localhost:11434/ >/dev/null 2>&1; then
    echo "Ollama is not running. Start it (the llama menu-bar icon), then run ./app.sh again."
    exit 1
fi

exec .venv/bin/streamlit run app_2.py
