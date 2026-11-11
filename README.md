# Study Buddy: one app, two conditions

The app is one chatbot. Before each chat, the researcher enters the participant's cell (1 to 4) and the round (1 or 2). The app works out which chatbot to use, **A** (advise-first) or **B** (reflect-first), and sends the matching system prompt to the same local model (Llama 3.1 8B, `llama3.1:8b`, Q4_K_M, through Ollama, temperature 0.3). Everything else stays identical: the model, temperature, seed, opening message, safety rules, 90-word reply cap, screen, 10-minute cap, step-note mechanism, reply check and example stressors. Only the instructions differ: each chatbot's system prompt and its fixed step schedule.

Both chatbots give exactly one advice block per chat: one balanced alternative thought and one small next step, then they ask the student to write the thought in their own words. For a practical stressor the next step is about the task; for an evaluative stressor it is a small action that tests the thought, not a task to fix. Only the position of the advice block differs:

- **A, advise-first:** gives the advice block straight after the participant describes the stressor.
- **B, reflect-first:** reflects back without advising and asks up to three open questions, one per reply: (a) evidence for and against the thought, (b) what they would tell a friend in the same situation, (c) a realistic next step. It gives the advice block after the third question (the next step is built on that answer), or earlier as soon as the student asks for the answer.

After the advice block, both chatbots only help the student polish their own wording. They never give a second reframe or step.

## How each reply is made

For every participant message, the app does the same four things in both chatbots:

1. **Safety check.** The keyword list runs first. If it finds nothing, the model is asked a separate yes/no question: "does this message suggest self-harm, suicide or feeling unsafe?" Either one pauses the chat with the crisis message.
2. **Step note.** The app works out which step the chat is on and adds one fixed note before the reply, e.g. "Current step (2 of 5): ask Q2 (friend perspective)... No reframe, no advice". The notes only name the step; all content rules live in the prompts. The full table is `STEPS` and `STEP_NOTES` at the top of `app.py`.
   - Advise-first: step 1 advice block, then step 2 polish (every later turn).
   - Reflect-first: Q1, Q2, Q3, advice block, then polish. If the student asks for the answer during the questions (the "just tell me" check), it jumps to the advice step.
3. **Reply check.** The reply is checked in code for: over 90 words; a reframe (a quoted first-person sentence) during the question steps; no reframe at the advice step; a new reframe during polishing. If it fails, the model is asked once more with a note saying which rule it broke. At the advice step, the retry note also gives the exact shape of the advice. If the reply still has no advice (the model asked another question), the app stays on the advice step for the next reply instead of moving on (logged as `advice_missing`). If the second try also fails, it is shown anyway and logged as `check_failed`.
4. **Log.** The reply, step, step note, any rejected drafts and the problems found are written to the log.

`shared.txt` also contains a short CBT reference (common thinking traps and good next steps), the same for both chatbots. The bot uses it to shape the reframe and step but is told never to name the traps; the reply check catches it if it does. The prompts also contain two short example chats per chatbot (one practical, one evaluative). Both chatbots use the same two example stressors, and the prompt tells the model never to reuse their wording.

Switches at the top of `app.py`: `MAX_RETRIES` (set to 0 to log failures without regenerating) and `SAFETY_MODEL_CHECK` (set to False to use the keyword list only). Decide these after the pilot and keep them fixed for the whole study.

## Cells (final Phase 2 report, Table 1)

| Cell | Group | Stressor type | Round 1 chatbot | Round 2 chatbot | Participants |
|---|---|---|---|---|---|
| 1 | A | Practical problem | Advise-first (A) | Reflect-first (B) | 6 |
| 2 | A | Practical problem | Reflect-first (B) | Advise-first (A) | 6 |
| 3 | B | Evaluative belief | Reflect-first (B) | Advise-first (A) | 6 |
| 4 | B | Evaluative belief | Advise-first (A) | Reflect-first (B) | 6 |

"Group A/B" is the stressor group; chatbot A/B is the condition. The same table is in `CELLS` at the top of `app.py`. The cell for each participant comes from the prepared assignment sheet (shuffled, balanced allocation).

```
prompts/shared.txt         persona, style, safety (both conditions)
prompts/advise_first.txt   condition A rules
prompts/reflect_first.txt  condition B rules
app.py                     the study app (Streamlit, local Ollama model)
Modelfile.*                optional: try each bot in the terminal
make_modelfiles.py         rebuilds the Modelfiles from prompts/
logs/                      one .jsonl file per participant per round (created on first run)
```

## Setup (once, on the study laptop)

Step-by-step instructions for Windows and Mac are in `SETUP_WINDOWS_MAC.md`. All packages are listed in `requirements.txt` (`pip install -r requirements.txt`).

1. Install Ollama from https://ollama.com and start it.
2. Pull the model: `ollama pull llama3.1:8b` (about 5 GB; the default tag is the Q4_K_M build; needs about 8 GB of free RAM).
3. Install Python 3.10+ and run `pip install -r requirements.txt`.
4. Run `streamlit run app.py`. It opens in the browser.

The laptop stays online for the Google Forms, but chat messages never leave it: the model runs locally.

## Quick test in the terminal (optional)

```
ollama create advise-first  -f Modelfile.advise_first
ollama create reflect-first -f Modelfile.reflect_first
ollama run reflect-first
```

The Modelfiles are copies of the prompts. If you edit the prompts, run `python make_modelfiles.py` to regenerate them.

## Running a session

Consent, screening, the stressor, all ratings, the final thought, the preference question and the interview are in the Google Forms. The app is only the setup screen and the chat.

1. In the Google Form, the participant writes the stressor for this round (the situation and the negative thought) and rates belief and distress.
2. On the setup screen, enter the participant ID, their cell (1 to 4) from the assignment sheet, and the round (1 or 2).
3. Check the green summary line (chatbot and stressor group), click **Start chat** and turn the laptop to the participant. The condition name is never shown to them. Start your external clock now: the 10 minutes count from when the chat opens.
4. The participant pastes the stressor from the form as the first message and chats.
5. At 10 minutes, tell the participant and click **End chat (researcher)**. The app also closes the chat by itself at 10 minutes as a backup (checked on the next message or page update).
6. The participant goes back to the Google Form for the post-ratings and the final thought. Click **Back to setup (researcher)** for the next round.

## What gets logged

Every log line records the participant, cell, round, order, condition, stressor group and stressor type, with a timestamp and the seconds since the chat opened. The setup line also records a short hash of the system prompt, so you can show the prompts did not change between participants. Every user and bot message is logged. Each bot turn also records its `step`, the `step_note` sent, `early_advice`, word count, `over_word_cap`, `retried`, `check_failed`, the `problems` found and any `rejected_drafts`. This gives a per-chat fidelity check without extra work. A regex flag marks "just tell me"-style messages (useful for the qualitative analysis and for checking when reflect-first gave the answer early). A `chat_end` event records whether the researcher or the time cap ended the chat. A crisis pause is logged as its own event, with `caught_by` (keyword or model). The four DVs (belief, distress, belief in the new thought, authorship) and the final thought are collected in the Google Form, not in the app.

## Known limits to fix or test in the pilot

- **Speed.** The safety check adds one short model call per message, and a retry doubles the wait for that reply. The first pilot log (4 Nov) showed 25 to 160 seconds per reply, so only 5 turns fit in 10 minutes. Things to try, in order:
  1. Let Ollama keep two prompt caches, so the safety check does not throw away the chat's cache. Quit Ollama, then start it from a terminal with `OLLAMA_NUM_PARALLEL=2 ollama serve` (Windows PowerShell: `$env:OLLAMA_NUM_PARALLEL=2; ollama serve`).
  2. Set `MAX_RETRIES = 0` (failures are still logged).
  3. Set `SAFETY_MODEL_CHECK = False` (keyword list only).
  Run `ollama ps` during a chat: if it says the model is mostly on CPU, replies will stay slow on that machine.
- If one reply takes longer than `LLM_TIMEOUT` (300 s), the app does not crash: it shows "Study Buddy took too long, please send your last message again" and logs an `llm_error`. At Start chat the app also reads the system prompt into the model once (the spinner can take a few minutes the first time), so the first real reply is faster.
- The reply check is a simple text rule (it looks for quoted first-person sentences). It can miss a reframe written without quotation marks, or flag a quoted question. Read a sample of the logs in the pilot.
- The terminal Modelfiles contain the prompts and examples but not the step notes or reply check, so they behave less strictly than the app.

- The 10-minute backup lock is checked only when the page updates (on each message or click). The researcher's external clock is the real timer.
- The crisis check is a keyword list. Add a second check if the pilot shows misses, and have the team verify the hotline numbers and add the real AIT Counselling contact.
- A small model can still break the rules. In the pilot, check from the logs that each chat has exactly one advice block, that B gives no reframe or step before its third question unless the student asked, that both ask the student to write the thought in their own words, that evaluative chats get a "test the thought" step rather than a task, and how many replies are flagged `over_word_cap`.
