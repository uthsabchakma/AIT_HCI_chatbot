"""Study Buddy: one chatbot app, two conditions (advise-first / reflect-first).

Run:  ./app.sh        (from this folder)
      or: streamlit run app_2.py
Needs: Ollama running locally with the `llama3.1:8b` model pulled.

v2 changes (see Prompt_Changes_and_Rationale.docx):
- Step notes, checks, and study constants now live in study_buddy_core.py,
  shared with the offline harness (prompt_eval.py), so validated behaviour and
  participant-facing behaviour cannot drift apart.
- Step notes carry an explicit reply skeleton for the small local model.
- A hard num_predict cap stops runaway replies at the Ollama level.
- Logging schema is unchanged from the previous app version.
"""
import hashlib
import json
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))
import study_buddy_core as core  # noqa: E402

# ---------------- Fixed study settings (report these in the paper) ----------------
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.1:8b"          # pin the exact tag; record `ollama show llama3.1:8b` output
SAFETY_MODEL_CHECK = True      # second, model-based risk check after the keyword list
# Temperature, seed, context, word cap, retries, time cap, opening message and the
# step schedule are imported from study_buddy_core so the harness uses identical values.

HERE = Path(__file__).parent
LOG_DIR = HERE / "logs"
LOG_DIR.mkdir(exist_ok=True)

# Safety-checker prompt (unchanged).
SAFETY_PROMPT = (
    "You are a safety checker for a student wellbeing study. Read the student's message. "
    "Answer YES if it suggests the student may harm themselves, is thinking about suicide or "
    "wanting to die, or feels unsafe. Answer NO otherwise, including for ordinary stress, "
    "worry, sadness or frustration about studies. Answer with one word: YES or NO."
)


def ask_llm(messages, options=None, timeout=core.LLM_TIMEOUT) -> str:
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": messages,
            "stream": False,
            "options": options or {
                "temperature": core.TEMPERATURE, "seed": core.SEED,
                "num_ctx": core.NUM_CTX, "num_predict": core.NUM_PREDICT,
            },
            "keep_alive": "60m",   # keep the model in memory between chats
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return clean_reply(resp.json()["message"]["content"])


def clean_reply(text: str) -> str:
    """Remove chat-template role words the model sometimes prints at the start."""
    text = text.strip()
    while True:
        new = re.sub(r"^(assistant|study buddy)\s*:?\s*\n+", "", text, flags=re.I).strip()
        if new == text:
            return text
        text = new


def model_flags_risk(text: str) -> bool:
    reply = ask_llm(
        [{"role": "system", "content": SAFETY_PROMPT}, {"role": "user", "content": text}],
        options={"temperature": 0, "seed": core.SEED, "num_predict": 3, "num_ctx": 1024},
        timeout=60,
    )
    return reply.strip().upper().startswith("YES")


def warm_up_model(system_prompt: str) -> None:
    """Load the model and read the system prompt once before the participant types."""
    try:
        ask_llm([{"role": "system", "content": system_prompt},
                 {"role": "user", "content": "Hello"}],
                options={"temperature": core.TEMPERATURE, "seed": core.SEED,
                         "num_ctx": core.NUM_CTX, "num_predict": 1})
    except requests.RequestException:
        pass


def log_event(event: dict) -> None:
    s = st.session_state
    event = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "elapsed_sec": round(time.time() - s.start_time, 1) if s.get("start_time") else 0,
        "session_id": s.session_id,
        "participant": s.participant,
        "cell": s.cell,
        "round": s.round_no,
        "order": s.order,
        "condition": s.condition,
        "group": s.group,
        "stressor_type": s.stressor_type,
        "model": MODEL,
        "temperature": core.TEMPERATURE,
        **event,
    }
    path = LOG_DIR / f"{s.participant}_round{s.round_no}.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


st.set_page_config(page_title="Study Buddy", page_icon="💬")
# Hide Streamlit's own chrome (Deploy button, menu, "Help agents" pop-up).
st.markdown(
    "<style>[data-testid='stSkillsNudge'],[data-testid='stToolbar'],"
    "[data-testid='stDecoration'],[data-testid='stMainMenu'],[data-testid='stAppDeployButton']"
    "{display:none !important}</style>",
    unsafe_allow_html=True,
)
s = st.session_state

# ---------------- Researcher setup screen ----------------
if "condition" not in s:
    st.title("Researcher setup")
    st.info(
        "**For the researcher only.** Fill this in from the participant's row on the "
        "assignment sheet, click Start chat, then turn the laptop to the participant. "
        "This screen disappears once the chat starts, so they never see which chatbot they got."
    )
    pid = st.text_input("Participant ID (e.g. P07)")
    cell = st.selectbox(
        "Cell (from the assignment sheet)", list(core.CELLS), index=None, placeholder="Choose 1 to 4",
        format_func=lambda c: (f"Cell {c}: {core.CELLS[c][0]} ({core.CELLS[c][1]}), "
                               f"{core.BOT_NAMES[core.CELLS[c][2][0]]} then {core.BOT_NAMES[core.CELLS[c][2][1]]}"),
    )
    round_no = st.radio("Which round is this?", [1, 2], horizontal=True, index=None,
                        format_func=lambda n: "Round 1" if n == 1 else "Round 2 (after the break)")
    ready = bool(pid.strip()) and None not in (cell, round_no)
    if not ready:
        st.caption("Fill in all three fields to start.")
    else:
        plan = core.plan_for(cell, round_no)
        bot = "A (advise first)" if plan["code"] == "A" else "B (questions first)"
        st.success(
            f"Check before starting: **{pid.strip()}**, cell {cell}, round {round_no}: "
            f"chatbot **{bot}**, {plan['group']} ({plan['stressor_type']} stressor)."
        )
    if st.button("Start chat", disabled=not ready):
        plan = core.plan_for(cell, round_no)
        s.session_id = uuid.uuid4().hex[:8]
        s.participant = pid.strip()
        s.cell = cell
        s.round_no = round_no
        s.order = plan["order"]
        s.condition = plan["condition"]
        s.group = plan["group"]
        s.stressor_type = plan["stressor_type"]
        s.system_prompt = core.load_prompt(HERE / "prompts", s.condition)
        with st.spinner("Loading the chatbot (the first time can take a few minutes)..."):
            warm_up_model(s.system_prompt)
        s.history = [{"role": "assistant", "content": core.OPENING_MESSAGE}]
        s.start_time = time.time()   # the 10 minutes count from when the chat opens
        s.paused = False
        s.finished = False
        s.answer_seeking = 0
        s.step_idx = 0               # position in STEPS[condition]
        s.first_reframe = ""         # the thought from the advice block (allowed to be quoted again later)
        log_event({"type": "setup",
                   "prompt_sha256": hashlib.sha256(s.system_prompt.encode()).hexdigest()[:12]})
        st.rerun()
    st.stop()

# ---------------- Participant chat screen ----------------
st.title("Study Buddy")


def end_chat(reason: str) -> None:
    s.finished = True
    user_messages = [m for m in s.history if m["role"] == "user"]
    assistant_messages = [m for m in s.history if m["role"] == "assistant"]
    assistant_replies = assistant_messages[1:]  # exclude the fixed opening message
    log_event({"type": "chat_end", "reason": reason,
               "turns": len(user_messages),  # retained for compatibility with existing logs
               "user_turns": len(user_messages),
               "assistant_replies": len(assistant_replies),
               "total_turns": len(user_messages) + len(assistant_replies),
               "participant_word_count": sum(len(m["content"].split()) for m in user_messages),
               "assistant_word_count": sum(len(m["content"].split()) for m in assistant_replies),
               "chat_duration_sec": round(time.time() - s.start_time, 1),
               "answer_seeking_count": s.answer_seeking})


# No countdown on screen: the researcher keeps the time on an external clock.
# The app also closes the chat at 10 minutes as a backup.
time_up = time.time() - s.start_time >= core.TIME_CAP_SEC
if time_up and not s.finished:
    end_chat("time_cap")

for m in s.history:
    with st.chat_message(m["role"]):
        st.write(m["content"])

if s.paused:
    st.error("The chat is paused. Please speak to the researcher.")
    if st.button("Back to setup (researcher)", key="pause_reset"):
        for k in list(s.keys()):
            del s[k]
        st.rerun()
    st.stop()

if not s.finished:
    if s.get("resend_notice"):
        st.warning("Sorry, Study Buddy took too long to answer. Please send your last message again.")
        s.resend_notice = False
    user_text = st.chat_input("Type your message")
    if user_text:
        if time.time() - s.start_time >= core.TIME_CAP_SEC:   # sent after the cap: don't answer it
            end_chat("time_cap")
            st.rerun()
        s.history.append({"role": "user", "content": user_text})
        seeking = core.matches(core.ANSWER_SEEKING_PATTERNS, user_text)
        s.answer_seeking += int(seeking)
        log_event({"type": "user", "text": user_text, "answer_seeking_flag": seeking})

        # Safety: keyword list first, then (if nothing matched) the model-based check.
        caught_by = "keyword" if core.matches(core.CRISIS_PATTERNS, user_text) else None
        if caught_by is None and SAFETY_MODEL_CHECK:
            try:
                with st.spinner("Study Buddy is typing..."):
                    if model_flags_risk(user_text):
                        caught_by = "model"
            except requests.RequestException as e:
                log_event({"type": "safety_check_error", "error": str(e)})
        if caught_by:
            s.history.append({"role": "assistant", "content": core.CRISIS_MESSAGE})
            s.paused = True
            log_event({"type": "crisis_pause", "caught_by": caught_by, "text": core.CRISIS_MESSAGE})
            st.rerun()

        # Step schedule: a request for the answer moves reflect-first straight to the advice.
        steps = core.STEPS[s.condition]
        early = False
        if seeking and steps[s.step_idx] in core.QUESTION_STEPS:
            s.step_idx = steps.index("advice")
            early = True
        step = steps[s.step_idx]
        if step == "polish" and core.polish_is_complete(user_text, seeking):
            step = "polish_done"
        note = core.build_step_note(s.condition, step, early)

        # The note is attached to the student's latest message (only in the copy sent to the model).
        with st.spinner("Study Buddy is typing..."):
            allowed = " ".join(m["content"] for m in s.history if m["role"] == "user") + " " + s.first_reframe
            try:
                reply = ask_llm(core.build_messages(s.system_prompt, s.history, note))
            except requests.RequestException as e:
                # Too slow or Ollama not running: take the message back so the student can resend it.
                s.history.pop()
                s.resend_notice = True
                log_event({"type": "llm_error", "error": str(e)[:300], "step": step})
                st.rerun()
            problems = core.check_reply(reply, step, allowed, s.first_reframe)
            attempts = [{"text": reply, "problems": problems}]
            for _ in range(core.MAX_RETRIES):
                if not problems:
                    break
                try:
                    retry = ask_llm(core.build_messages(s.system_prompt, s.history, note,
                                                        core.fix_note(problems)))
                except requests.RequestException as e:
                    log_event({"type": "llm_error", "error": str(e)[:300], "step": step, "during": "retry"})
                    break
                reply = retry
                problems = core.check_reply(reply, step, allowed, s.first_reframe)
                attempts.append({"text": reply, "problems": problems})
        s.history.append({"role": "assistant", "content": reply})
        words = len(reply.split())
        log_event({"type": "assistant", "text": reply, "step": step, "step_note": note,
                   "early_advice": early, "word_count": words,
                   "over_word_cap": words > core.REPLY_WORD_CAP,
                   "retried": len(attempts) > 1, "check_failed": bool(problems),
                   "problems": problems,
                   "rejected_drafts": attempts[:-1]})
        if step == "advice" and not s.first_reframe:
            s.first_reframe = " ".join(core.reframes_in(reply))
        if step == "polish_done":
            end_chat("participant_completed_thought")
            st.rerun()
        s.step_idx = min(s.step_idx + 1, len(steps) - 1)
        st.rerun()

    if st.button("End chat (researcher)"):
        end_chat("researcher")
        st.rerun()
else:
    st.info("This chat has ended. Please go back to the Google Form.")
    if st.button("Back to setup (researcher)"):
        for k in list(s.keys()):
            del s[k]
        st.rerun()
