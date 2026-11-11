# StudyBuddy — one folder, one terminal

Everything for the Phase 2 experiment lives in this folder: the chatbot app
(both conditions), the revised prompts, and the offline evaluation harness.
Both scripts below create a private Python environment (`.venv`) inside the
folder on first use — no separate installs, no activation, nothing outside
this folder.

Your previous app folder is not modified and stays as the rollback copy.

## Everyday commands (from this folder)

```bash
cd ~/Downloads/StudyBuddy

./eval.sh --mock     # 10-second plumbing check, no Ollama needed
./eval.sh            # full A/B: 8 personas x 2 conditions x legacy/new (~30-60 min)
./app.sh             # participant sessions; opens http://localhost:8501
```

`./app.sh` needs Ollama running (the llama menu-bar icon) with `llama3.1:8b`
pulled. Stop the app with Ctrl+C.

If macOS refuses to run a script ("cannot be verified"), run it as
`bash app.sh` instead, or approve it once under System Settings → Privacy &
Security.

Useful harness variants (arguments pass straight through):

```bash
./eval.sh --pipeline new                          # new prompts only, faster
./eval.sh --pipeline new --persons pr_thesis,ev_quiz   # subset of personas
./eval.sh --model qwen2.5:7b-instruct --pipeline new   # reference cross-check only
```

## What the harness writes (eval_out/)

- `report.md` — compliance, grounding, filler, leak, retry, and latency rates
  per pipeline × condition, plus per-persona results
- `transcripts/` — one file per chat: the step note sent to the model, every
  draft (rejected ones included), and the checks that fired
- `results.json` — machine-readable copy of everything

What good looks like in `report.md`: the `new` columns show compliant ≈ 100%
(after at most one regeneration), grounding clearly above the legacy column,
and filler/reply at 0. Re-run the harness after any prompt edit and keep the
reports with the study records. The safety path (crisis keywords, fixed crisis
message) is app-side and is not exercised by the harness.

## Folder contents

```
StudyBuddy/
├── app.sh / eval.sh        launchers (create .venv on first use)
├── app_2.py                the app (both conditions)
├── study_buddy_core.py     step schedule, step notes, reply checks (shared with the harness)
├── prompts/                the revised prompt files (live)
├── prompts_v1_original/    your previous prompt files (kept for the A/B comparison)
├── prompt_eval.py          the harness itself
├── .streamlit/             same Streamlit config as before (no telemetry, no deploy button)
├── logs/                   chat logs land here; your two earlier test logs are included
├── requirements.txt        streamlit + requests
└── Prompt_Changes_and_Rationale.docx   what changed and why (also as .pdf)
```

The behavioural contract is unchanged: same three questions, same advice
block, replies under 90 words, same safety message, same logging schema.
Model settings stay llama3.1:8b, temperature 0.3, seed 42. Cross-model runs
are reference material only.

## Rollback

Run the app from your previous folder exactly as before. Nothing on it has
changed, and `prompts_v1_original/` here also preserves the old prompt files.
