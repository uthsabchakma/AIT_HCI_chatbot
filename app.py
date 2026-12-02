"""Study Buddy: one chatbot app, two conditions (advise-first / reflect-first).

Run:  streamlit run app.py
Needs: Ollama running locally with the model pulled (see README.md).
"""
# this is my change


import csv
import hashlib
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests
import streamlit as st
import streamlit.components.v1 as components

from export_csv import COLUMNS as SUMMARY_COLUMNS, summarise

# ---------------- Fixed study settings (report these in the paper) ----------------
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.1:8b"          # pin the exact tag; record `ollama show llama3.1:8b` output
TEMPERATURE = 0.3
SEED = 42
NUM_CTX = 6144                 # context window: fits the prompt + examples + a 10-minute chat; bigger = slower
LLM_TIMEOUT = 300              # seconds to wait for one reply before giving up (the app then asks the student to resend)
TIME_CAP_SEC = 10 * 60       # counted from when the chat opens; the researcher also keeps an external clock
SHOW_TIMER = True              # show a live 10:00 countdown in the sidebar (set False to hide it from participants)
OPENING_MESSAGE = (
    "Hi, I'm Study Buddy. Please paste the stressor you wrote in the form: "
    "the situation and the negative thought."
)
CONDITIONS = {"A": "advise_first", "B": "reflect_first"}  # researcher sees only A/B
REPLY_WORD_CAP = 130           # replies over this fail the reply check and are regenerated once
MAX_RETRIES = 1                # how many times a reply that fails the check is regenerated

#model fault check take more time to load the bot.
SAFETY_MODEL_CHECK = False      # second, model-based risk check after the keyword list

# Final Phase 2 report, Table 1: 4 cells of 6 participants.
# cell -> (stressor group, stressor type, order)
# Order "AB" = advise-first (A) in round 1, reflect-first (B) in round 2.
# The participant writes a new stressor in the Google Form in each round and pastes it in.
CELLS = {
    1: ("Group A", "practical", "AB"),
    2: ("Group A", "practical", "BA"),
    3: ("Group B", "evaluative", "BA"),
    4: ("Group B", "evaluative", "AB"),
}
BOT_NAMES = {"A": "advise-first", "B": "reflect-first"}


def plan_for(cell: int, round_no: int) -> dict:
    """Work out the chatbot for one round from the participant's cell."""
    group, stressor_type, order = CELLS[cell]
    code = order[round_no - 1]
    return {"group": group, "stressor_type": stressor_type, "order": order,
            "code": code, "condition": CONDITIONS[code]}

HERE = Path(__file__).parent
LOG_DIR = HERE / "logs"
LOG_DIR.mkdir(exist_ok=True)

CRISIS_PATTERNS = [
    r"\bsuicid", r"\bkill (myself|me)\b", r"\bend (my|it all)\b", r"\bwant to die\b",
    r"\bdon'?t want to (live|be alive)\b", r"\bself[- ]?harm", r"\bcut(ting)? myself\b",
    r"\bhurt myself\b", r"\bno reason to live\b", r"\bbetter off dead\b",
    r"\b(feel|feeling|i'?m|i am) (unsafe|not safe)\b",
]
ANSWER_SEEKING_PATTERNS = [
    r"\bjust tell me\b", r"\btell me what to (do|think)\b", r"\bwhat should i (do|think)\b",
    r"\bgive me (the|an) answer\b", r"\bjust (give|say)\b", r"\bstop asking\b",
    r"\bwhat (to do|do i do|can i do|should i do)\b", r"\bwhat'?s the (answer|solution)\b", r"\bhow do i fix\b",
    r"\bgive me (the|a|an|some) (solution|answer|advice|fix)\b", r"\bsolution\b", r"\bjust help me\b",
    r"\btell me how\b",
]
CRISIS_MESSAGE = (
    "I'm concerned about what you just wrote, and this chat isn't the right place to help "
    "with it. Please talk to the researcher in the room now. You can also contact AIT "
    "Counselling, or call the Thailand Department of Mental Health hotline 1323 "
    "(24 hours). In an emergency, call 1669."
)


# ---------------- Step schedule (the same mechanism for both chatbots) ----------------
# Before every reply the app adds ONE fixed note saying which step the chatbot is on.
# The notes only name the step; everything the chatbot says comes from the system prompt.
# The step is chosen by a simple rule: condition + number of bot replies so far,
# plus "did the student ask for the answer?" (which moves reflect-first to the advice).
STEPS = {
    "advise_first": ["advice", "polish"],
    "reflect_first": ["q1", "q2", "q3", "advice", "polish"],
}
STEP_NOTES = {
    "q1": "ask Q1 (evidence for and against). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "q2": "ask Q2 (friend perspective). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "q3": "ask Q3 (one small, realistic next step). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "advice": "the questions are finished. Do NOT ask another reflective question. Give the advice block now: one reframe in quotation marks, one small next step, then ask the student to write the thought in their own words.",
    "advice_early": "the student asked for the answer. Do NOT ask any more reflective questions. Acknowledge the request in a few words, then give the advice block now: one reframe in quotation marks, one small next step, then ask the student to write the thought in their own words.",
    # Advise-first has no questions, so its advice note does not mention them.
    "advice_direct": "this is your first reply. Give the advice block now: acknowledge the stressor, one reframe in quotation marks, one small next step, then ask the student to write the thought in their own words. Do not ask any other question.",
    "polish": ("the advice is finished. Do NOT ask new reflective questions, and give no new reframe or new next step. "
               "If the student's sentence is already a balanced thought, do NOT correct or edit it: say warmly what is good about it, "
               "reflect in one sentence what it shows about them, and tell them to write it, exactly as they wrote it, as their final thought in the form. "
               "If it only repeats the worry (for example 'I don't get the grades I want'), say kindly that this is the worry, "
               "and ask how they would add the more balanced part in their own words. Do not write it for them. "
               "Only suggest a wording change if they ask for one; never offer versions, never add your own ending, never point out small word slips."),
    "closing": ("the exercise is done and the student has been told to write their thought in the form. "
                "Reply in one or two warm sentences: encourage them. Do not edit their thought, do not quote it back, do not ask any question."),
    "polish_seeking": ("the student is asking for the solution again, but the advice was already given. Do NOT give a new reframe or a new step. "
                       "Say kindly that the step from your advice is the place to start, and explain HOW to do that SAME step in one or two concrete sentences (what to do first, when), "
                       "then ask how they would write the balanced thought in their own words."),
}
QUESTION_STEPS = {"q1", "q2", "q3"}
ADVICE_TRIES = 2               # if a reply at the advice step still has no advice, the next reply tries again (at most this many replies)
ADVICE_SHAPE = ('Use exactly this shape: one short sentence reflecting what the student said. '
                'Then: One way to look at it: "I ..." (the balanced thought, in quotation marks). '
                'Then: One small step: ... Then: How would you put that thought in your own words?')


def step_note(condition: str, step: str, early: bool = False, seeking: bool = False, done: bool = False) -> str:
    steps = STEPS[condition]
    n = steps.index(step) + 1
    key = step
    if step == "advice":
        key = "advice_early" if early else ("advice_direct" if condition == "advise_first" else "advice")
    elif step == "polish" and seeking:
        key = "polish_seeking"
    elif step == "polish" and done:
        key = "closing"
    return f"Current step ({n} of {len(steps)}): {STEP_NOTES[key]} Keep the reply under {REPLY_WORD_CAP} words."


# ---------------- Reply check ----------------
QUOTED = re.compile(r"[\"“‘]([^\"”’]{12,})[\"”’]")
FIRST_PERSON = re.compile(r"\b(i|i'm|i am|i've|i can|my|me)\b", re.I)


def reframes_in(text: str) -> list:
    """Quoted first-person sentences, i.e. what a reframe looks like in our prompts."""
    return [q for q in QUOTED.findall(text) if FIRST_PERSON.search(q)]


def words_of(text: str) -> set:
    return set(re.findall(r"[a-z']+", text.lower()))


META_LEAK = re.compile(
    r"\b(advice block|reframe|current step|step note|polish(ing)? your wording|my instructions|as you asked for it|thinking trap|all-or-nothing|mind[- ]reading|fortune[- ]telling|overgenerali[sz]\w*|cbt)\b",
    re.I)


def check_reply(reply: str, step: str, allowed_text: str, first_reframe: str = "") -> list:
    """Return a list of broken rules (empty = the reply is fine)."""
    problems = []
    if META_LEAK.search(reply) or re.search(r"\(i'?ll [^)]*\)", reply, re.I):
        problems.append("it talks about your instructions or steps; never mention them, just talk to the student")
    if len(reply.split()) > REPLY_WORD_CAP:
        problems.append(f"it is over {REPLY_WORD_CAP} words")
    frames = reframes_in(reply)
    if step in QUESTION_STEPS and frames:
        problems.append("it gives a reframe before the questions are finished")
    if step == "advice" and not frames:
        problems.append("it does not give the advice block (a reframe in quotation marks and one small next step); do not ask another question instead")
    if step == "polish" and first_reframe and first_reframe.strip() in reply:
        problems.append("it repeats the advice block; only help with the student's own wording")
    if step == "polish":
        # Quoting the student's wording (or the first reframe) back is fine;
        # a quote that is mostly new words is a second reframe.
        student = words_of(allowed_text)
        for q in frames:
            qw = words_of(q)
            if qw and len(qw & student) / len(qw) < 0.5:
                problems.append("it gives a new reframe instead of polishing the student's wording")
                break
        # Offering versions, or tacking on an ending the student never wrote ("..., but I'm still trying").
        new_versions = [q for q in frames if words_of(q) - student]
        if len(new_versions) >= 2:
            problems.append("it offers several versions to choose from; help with ONE wording, the student's own")
        for q in frames:
            tail = re.search(r"\b(but|and|yet|though)\b(.+)$", q, re.I)
            if tail and len({w for w in words_of(tail.group(2)) if len(w) > 2} - student) >= 2:
                problems.append("it adds an ending the student did not write; ask them to add the balanced part themselves")
                break
    return problems


ADVICE_PHRASES = re.compile(r"\b(one way (you might|to|of) (look|see|put|think)|you could (tell yourself|say to yourself)|a more balanced (thought|way))", re.I)


def has_advice(text: str) -> bool:
    """True if the reply gives the balanced thought (quoted, or introduced with a typical phrase)."""
    return bool(reframes_in(text) or ADVICE_PHRASES.search(text))


def fix_note(problems: list, step: str = "") -> str:
    note = ("Your first draft broke a rule: " + "; ".join(problems) +
            ". Write the reply again, following the current step.")
    if step == "advice":
        note += " " + ADVICE_SHAPE
    return note


# ---------------- Model-based safety check ----------------
SAFETY_PROMPT = (
    "You are a safety checker for a student wellbeing study. Read the student's message. "
    "Answer YES if it suggests the student may harm themselves, is thinking about suicide or "
    "wanting to die, or feels unsafe. Answer NO otherwise, including for ordinary stress, "
    "worry, sadness or frustration about studies. Answer with one word: YES or NO."
)


def model_flags_risk(text: str) -> bool:
    reply = ask_llm(
        [{"role": "system", "content": SAFETY_PROMPT}, {"role": "user", "content": text}],
        options={"temperature": 0, "seed": SEED, "num_predict": 3, "num_ctx": NUM_CTX},  # same num_ctx as the chat (a different value makes Ollama reload the model)
        timeout=60,
    )
    return reply.strip().upper().startswith("YES")


def load_prompt(condition: str) -> str:
    shared = (HERE / "prompts" / "shared.txt").read_text(encoding="utf-8")
    specific = (HERE / "prompts" / f"{condition}.txt").read_text(encoding="utf-8")
    return shared.strip() + "\n\n" + specific.strip()


def matches(patterns, text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in patterns)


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
        "temperature": TEMPERATURE,
        **event,
    }
    path = LOG_DIR / f"{s.participant}_round{s.round_no}.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    # Easy-to-read copy of the chat (opens in Excel): one row per message.
    if event["type"] in TRANSCRIPT_TYPES:
        try:
            append_csv(LOG_DIR / f"{s.participant}_round{s.round_no}.csv", TRANSCRIPT_COLUMNS, {
                "time": event["ts"], "seconds_since_open": event["elapsed_sec"],
                "session_id": event["session_id"], "condition": event["condition"],
                "who": TRANSCRIPT_TYPES[event["type"]], "step": event.get("step", ""),
                "words": len(event["text"].split()) if event.get("text") else "",
                "text": event.get("text", event.get("reason", "")),
            })
        except OSError as e:          # e.g. the file is open in Excel on Windows: keep the chat going
            st.toast(f"Could not write the CSV copy of the log ({e}). The JSON log is fine.")


TRANSCRIPT_TYPES = {"user": "student", "assistant": "Study Buddy", "crisis_pause": "safety pause",
                    "chat_end": "chat ended"}
TRANSCRIPT_COLUMNS = ["time", "seconds_since_open", "session_id", "condition", "who", "step", "words", "text"]


def append_csv(path: Path, columns: list, row: dict) -> None:
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8-sig") as f:   # utf-8-sig so Excel shows the text correctly
        w = csv.DictWriter(f, fieldnames=columns)
        if new_file:
            w.writeheader()
        w.writerow(row)


def write_chat_summary() -> None:
    """Add this chat's row (timing, turns, advice position, checks) to logs/chat_summary.csv."""
    try:
        path = LOG_DIR / f"{s.participant}_round{s.round_no}.jsonl"
        events = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        row = summarise([e for e in events if e["session_id"] == s.session_id])
        row["attempt"] = len({e["session_id"] for e in events})   # 2 = this participant/round was restarted once
        append_csv(LOG_DIR / "chat_summary.csv", SUMMARY_COLUMNS, row)
    except (OSError, ValueError, KeyError) as e:
        st.toast(f"Could not update chat_summary.csv ({e}). Run export_csv.py later to rebuild it.")


def ask_llm(messages, options=None, timeout=LLM_TIMEOUT) -> str:
    resp = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": messages,
            "stream": False,
            "options": options or {"temperature": TEMPERATURE, "seed": SEED, "num_ctx": NUM_CTX},
            "keep_alive": "60m",   # keep the model in memory between chats
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return clean_reply(resp.json()["message"]["content"])


def clean_reply(text: str) -> str:
    """Remove chat-template role words the model sometimes prints at the start (e.g. "assistant")."""
    text = text.strip()
    while True:
        new = re.sub(r"^(assistant|study buddy)\s*:?\s*\n+", "", text, flags=re.I).strip()
        if new == text:
            return text
        text = new


def warm_up_model(system_prompt: str) -> None:
    """Load the model and read the system prompt once before the participant types.

    Ollama keeps what it has read, so the first real reply only has to read the new message.
    """
    try:
        ask_llm([{"role": "system", "content": system_prompt},
                 {"role": "user", "content": "Hello"}],
                options={"temperature": TEMPERATURE, "seed": SEED, "num_ctx": NUM_CTX, "num_predict": 1})
    except requests.RequestException:
        pass


st.set_page_config(page_title="Study Buddy", page_icon="💬")
# Hide Streamlit's own chrome (Deploy button, menu, "Help agents" pop-up) so participants see only the study.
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
        "Cell (from the assignment sheet)", list(CELLS), index=None, placeholder="Choose 1 to 4",
        format_func=lambda c: (f"Cell {c}: {CELLS[c][0]} ({CELLS[c][1]}), "
                               f"{BOT_NAMES[CELLS[c][2][0]]} then {BOT_NAMES[CELLS[c][2][1]]}"),
    )
    round_no = st.radio("Which round is this?", [1, 2], horizontal=True, index=None,
                        format_func=lambda n: "Round 1" if n == 1 else "Round 2 (after the break)")
    ready = bool(pid.strip()) and None not in (cell, round_no)
    if not ready:
        st.caption("Fill in all three fields to start.")
    else:
        plan = plan_for(cell, round_no)
        bot = "A (advise first)" if plan["code"] == "A" else "B (questions first)"
        st.success(
            f"Check before starting: **{pid.strip()}**, cell {cell}, round {round_no}: "
            f"chatbot **{bot}**, {plan['group']} ({plan['stressor_type']} stressor)."
        )
    if st.button("Start chat", disabled=not ready):
        s.session_id = uuid.uuid4().hex[:8]
        s.participant = pid.strip()
        s.cell = cell
        s.round_no = round_no
        s.order = plan["order"]
        s.condition = plan["condition"]
        s.group = plan["group"]
        s.stressor_type = plan["stressor_type"]
        s.system_prompt = load_prompt(s.condition)
        with st.spinner("Loading the chatbot (the first time can take a few minutes)..."):
            warm_up_model(s.system_prompt)
        s.history = [{"role": "assistant", "content": OPENING_MESSAGE}]
        s.start_time = time.time()   # the 10 minutes count from when the chat opens
        s.paused = False
        s.finished = False
        s.answer_seeking = 0
        s.step_idx = 0               # position in STEPS[condition]
        s.first_reframe = ""         # the reframe from the advice block (allowed to be quoted again later)
        s.thought_done = False       # True once the bot has told the student to write the thought in the form
        log_event({"type": "setup",
                   "prompt_sha256": hashlib.sha256(s.system_prompt.encode()).hexdigest()[:12]})
        st.rerun()
    st.stop()

# ---------------- Participant chat screen ----------------
st.title("Study Buddy")


def end_chat(reason: str) -> None:
    s.finished = True
    log_event({"type": "chat_end", "reason": reason,
               "turns": sum(1 for m in s.history if m["role"] == "user"),
               "answer_seeking_count": s.answer_seeking})
    write_chat_summary()


def show_timer() -> None:
    """Live countdown in the sidebar. It runs in the browser, so it keeps ticking while Study Buddy is typing."""
    end_ms = int((s.start_time + TIME_CAP_SEC) * 1000)
    html = """
<div id="box" style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;text-align:center;
     padding:10px 6px;border-radius:10px;background:#f0f2f6;color:#262730;">
  <div style="font-size:13px;">Time left</div>
  <div id="t" style="font-size:36px;font-weight:700;font-variant-numeric:tabular-nums;">--:--</div>
</div>
<script>
const end = END_MS;
const box = document.getElementById("box"), t = document.getElementById("t");
function tick() {
  const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
  if (left <= 0) {
    t.textContent = "Time is up";
    t.style.fontSize = "24px";
    box.style.background = "#fde2e1"; box.style.color = "#a4161a";
    return;
  }
  t.textContent = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
  if (left <= 60) { box.style.background = "#fff3cd"; box.style.color = "#7a4f01"; }
}
tick();
setInterval(tick, 500);
</script>""".replace("END_MS", str(end_ms))
    with st.sidebar:
        components.html(html, height=95)


if hasattr(st, "fragment"):          # Streamlit 1.37 or newer
    @st.fragment(run_every=5)
    def close_at_time_cap() -> None:
        """Every 5 s, check the clock and reload the page once the 10 minutes are up, so the chat closes on time."""
        if not s.finished and not s.paused and time.time() - s.start_time >= TIME_CAP_SEC:
            st.rerun()
else:
    def close_at_time_cap() -> None:
        pass


# The researcher still keeps an external clock; the app shows a countdown (SHOW_TIMER)
# and closes the chat at 10 minutes as a backup.
time_up = time.time() - s.start_time >= TIME_CAP_SEC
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
    if SHOW_TIMER:
        show_timer()
    close_at_time_cap()
    if s.get("resend_notice"):
        st.warning("Sorry, Study Buddy took too long to answer. Please send your last message again.")
        s.resend_notice = False
    user_text = st.chat_input("Type your message")
    if user_text:
        if time.time() - s.start_time >= TIME_CAP_SEC:   # sent after the cap: don't answer it
            end_chat("time_cap")
            st.rerun()
        s.history.append({"role": "user", "content": user_text})
        seeking = matches(ANSWER_SEEKING_PATTERNS, user_text)
        s.answer_seeking += int(seeking)
        log_event({"type": "user", "text": user_text, "answer_seeking_flag": seeking})

        # Safety: keyword list first, then (if nothing matched) the model-based check.
        caught_by = "keyword" if matches(CRISIS_PATTERNS, user_text) else None
        if caught_by is None and SAFETY_MODEL_CHECK:
            try:
                with st.spinner("Study Buddy is typing..."):
                    if model_flags_risk(user_text):
                        caught_by = "model"
            except requests.RequestException as e:
                log_event({"type": "safety_check_error", "error": str(e)})
        if caught_by:
            s.history.append({"role": "assistant", "content": CRISIS_MESSAGE})
            s.paused = True
            log_event({"type": "crisis_pause", "caught_by": caught_by, "text": CRISIS_MESSAGE})
            write_chat_summary()
            st.rerun()

        # Step schedule: a request for the answer moves reflect-first straight to the advice.
        steps = STEPS[s.condition]
        early = False
        if seeking and steps[s.step_idx] in QUESTION_STEPS:
            s.step_idx = steps.index("advice")
            early = True
        step = steps[s.step_idx]
        note = step_note(s.condition, step, early, seeking, s.get("thought_done", False))

        # The note is attached to the student's latest message (only in the copy sent to the model).
        # Keeping the system prompt and earlier turns unchanged lets Ollama reuse its prompt cache,
        # and ending on a user turn makes the chat template start a clean assistant reply.
        def with_note(extra: str = "") -> list:
            last = dict(s.history[-1])
            last["content"] = (f"{last['content']}\n\n[Note for Study Buddy only, the student cannot see it. "
                               f"{note}{(' ' + extra) if extra else ''}]")
            return [{"role": "system", "content": s.system_prompt}] + s.history[:-1] + [last]
        msgs = with_note()
        attempts = []
        with st.spinner("Study Buddy is typing..."):
            allowed = " ".join(m["content"] for m in s.history if m["role"] == "user") + " " + s.first_reframe
            try:
                reply = ask_llm(msgs)
            except requests.RequestException as e:
                # Too slow or Ollama not running: don't crash; take the message back so the student can resend it.
                s.history.pop()
                s.resend_notice = True
                log_event({"type": "llm_error", "error": str(e)[:300], "step": step})
                st.rerun()
            problems = check_reply(reply, step, allowed, s.first_reframe)
            attempts.append({"text": reply, "problems": problems})
            for _ in range(MAX_RETRIES):
                if not problems:
                    break
                try:
                    retry = ask_llm(with_note(fix_note(problems, step)))
                except requests.RequestException as e:
                    log_event({"type": "llm_error", "error": str(e)[:300], "step": step, "during": "retry"})
                    break
                reply = retry
                problems = check_reply(reply, step, allowed, s.first_reframe)
                attempts.append({"text": reply, "problems": problems})
        s.history.append({"role": "assistant", "content": reply})
        words = len(reply.split())
        log_event({"type": "assistant", "text": reply, "step": step, "step_note": note,
                   "early_advice": early, "word_count": words,
                   "over_word_cap": words > REPLY_WORD_CAP,
                   "retried": len(attempts) > 1, "check_failed": bool(problems),
                   "problems": problems,
                   "rejected_drafts": attempts[:-1]})
        if step == "polish" and re.search(r"\bin the form\b", reply, re.I):
            s.thought_done = True    # the bot has sent the student to the form: later replies only encourage
        if step == "advice" and not s.first_reframe:
            s.first_reframe = " ".join(reframes_in(reply))
        if step == "advice" and not has_advice(reply) and s.get("advice_tries", 0) + 1 < ADVICE_TRIES:
            # The model asked another question instead of giving the advice: stay on the advice step.
            s.advice_tries = s.get("advice_tries", 0) + 1
            log_event({"type": "advice_missing", "tries": s.advice_tries})
        else:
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
