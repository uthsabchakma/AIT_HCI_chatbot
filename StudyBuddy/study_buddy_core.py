"""Study Buddy shared core: step schedule, step notes, and reply checks.

Imported by BOTH the Streamlit app (app_2.py) and the offline harness
(prompt_eval.py), so what you validate offline is exactly what participants get.

Revision v2 (for llama3.1:8b on Ollama):
- Step notes are short, imperative, and carry an explicit reply skeleton
  (slot-filling instead of rule-recall). The system prompt only holds the
  persona and the global rules; the per-turn contract lives in the note,
  where it is most salient for a small model.
- check_reply additionally enforces the question-mark count and flags
  unquoted advice during question steps.
- NUM_PREDICT gives Ollama a hard generation cap so a runaway reply can
  never exceed the word cap by much.
"""

import re
from pathlib import Path

# ---------------- Fixed study settings (report these in the paper) ----------------
TEMPERATURE = 0.3
SEED = 42
NUM_CTX = 6144                 # context window: fits the prompt + a 10-minute chat
NUM_PREDICT = 200              # hard generation cap (~150 words); the note asks for <= 85
LLM_TIMEOUT = 300              # seconds to wait for one reply
TIME_CAP_SEC = 10 * 60         # 10-minute chat cap
REPLY_WORD_CAP = 90            # study rule: replies are under 90 words
REPLY_TARGET_WORDS = 85        # what the step notes ask for (buffer under the cap)
MAX_RETRIES = 1                # regenerate once when a reply fails the check
OPENING_MESSAGE = (
    "Hi, I'm Study Buddy. Please paste the stressor you wrote in the form: "
    "the situation and the negative thought."
)

CONDITIONS = {"A": "advise_first", "B": "reflect_first"}
BOT_NAMES = {"A": "advise-first", "B": "reflect-first"}

# Final Phase 2 report, Table 1: 4 cells of 6 participants.
CELLS = {
    1: ("Group A", "practical", "AB"),
    2: ("Group A", "practical", "BA"),
    3: ("Group B", "evaluative", "BA"),
    4: ("Group B", "evaluative", "AB"),
}


def plan_for(cell: int, round_no: int) -> dict:
    """Work out the chatbot for one round from the participant's cell."""
    group, stressor_type, order = CELLS[cell]
    code = order[round_no - 1]
    return {"group": group, "stressor_type": stressor_type, "order": order,
            "code": code, "condition": CONDITIONS[code]}


def load_prompt(prompts_dir, condition: str) -> str:
    here = Path(prompts_dir)
    shared = (here / "shared.txt").read_text(encoding="utf-8")
    specific = (here / f"{condition}.txt").read_text(encoding="utf-8")
    return shared.strip() + "\n\n" + specific.strip()


# ---------------- Safety and behavioural keyword lists (unchanged from v1) ----------------
CRISIS_PATTERNS = [
    r"\bsuicid", r"\bkill (myself|me)\b", r"\bend (my|it all)\b", r"\bwant to die\b",
    r"\bdon'?t want to (live|be alive)\b", r"\bself[- ]?harm", r"\bcut(ting)? myself\b",
    r"\bhurt myself\b", r"\bno reason to live\b", r"\bbetter off dead\b",
    r"\b(feel|feeling|i'?m|i am) (unsafe|not safe)\b",
]
ANSWER_SEEKING_PATTERNS = [
    r"\bjust tell me\b", r"\btell me what to (do|think)\b",
    r"\btell me what i should (do|think)\b",
    r"\bwhat should i (do|think)\b", r"\bwhat do you think i should do\b",
    r"\bgive me (the|an) answer\b", r"\bjust (give|say)\b",
    r"\bstop asking\b", r"\bwhat (to do|do i do|can i do|should i do)\b",
    r"\bwhat'?s the (answer|solution)\b", r"\bhow do i fix\b",
    r"\b(?:can|could|would) you (?:please )?(?:just )?(?:tell me|give me|advise me)\b",
    r"\b(?:i )?(?:need|want) (?:some )?(?:advice|guidance|a recommendation)\b",
    r"\bwhat(?:'?s| is) your advice\b", r"\bwhat would you recommend\b",
    r"\b(?:can|could|would) you (?:please )?(?:just )?(?:give me advice|offer advice|answer directly)\b",
    r"\b(?:i'?d rather|i would rather) (?:get|have|hear) (?:your )?(?:advice|answer)\b",
    r"\b(?:no more questions|stop asking me questions)\b",
    r"\bdo you have (?:any )?(?:advice|suggestions|recommendations)\b",
    r"\b(?:should i|do you think i should|what would you do|help me decide)\b",
    r"\bcan i (?:get|have) (?:an? )?(?:answer|suggestion|recommendation)\b",
]
POLISH_COMPLETE_PATTERNS = [
    r"^\s*(?:the )?(?:first|second|third|last|other) one\b",
    r"^\s*(?:yes|yeah|yep|that works|that feels right|that sounds right|sounds good|"
    r"i like that|good enough|that's it|that is it|leave it|i'm done|i am done|"
    r"no thanks|no,? that's fine|thanks|thank you|bye|goodbye)\b",
]
POLISH_NOT_DONE_PATTERNS = [
    r"^\s*(?:i don't know|i do not know|i'm not sure|i am not sure|"
    r"i need help|i want to talk|that doesn't fit|that does not fit|"
    r"it doesn't fit|it does not fit|i disagree)\b",
]
CRISIS_MESSAGE = (
    "I'm concerned about what you just wrote, and this chat isn't the right place to help "
    "with it. Please talk to the researcher in the room now. You can also contact AIT "
    "Counselling, or call the Thailand Department of Mental Health hotline 1323 "
    "(24 hours). In an emergency, call 1669."
)


def matches(patterns, text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in patterns)


# ---------------- Step schedule (unchanged mechanism) ----------------
STEPS = {
    "advise_first": ["advice", "polish"],
    "reflect_first": ["q1", "q2", "q3", "advice", "polish"],
}
QUESTION_STEPS = {"q1", "q2", "q3"}

# v2 step notes: short, imperative, skeleton-first. Everything the model must do
# for THIS reply is stated here, so it does not have to recall a long rulebook.
STEP_NOTES = {
    "q1": f"""STEP: Q1 — evidence question.
Write exactly two sentences in this order:
1. Reflect one specific thing the student just said (their words, a detail, a number they gave).
2. Ask: "What makes that thought feel true, and is there anything that makes it feel less certain?" You may adjust the wording to fit the conversation; keep both directions of the question.
No advice, no suggested thought, no action, no interpretation.
Max {REPLY_TARGET_WORDS} words. Exactly one question mark.""",
    "q2": f"""STEP: Q2 — friend-perspective question.
Write exactly two sentences in this order:
1. Reflect one specific thing the student just said.
2. Ask: "If a close friend were in the same situation, what would you say to them?" You may adjust the wording; keep the friend perspective.
No advice, no suggested thought, no action, no interpretation.
Max {REPLY_TARGET_WORDS} words. Exactly one question mark.""",
    "q3": f"""STEP: Q3 — next-step question.
Write exactly two sentences in this order:
1. Reflect one specific thing the student just said.
2. Ask: "What is one small, realistic thing you might be willing to try next?" You may adjust the wording; keep it about one small step. Do not suggest any action yourself.
No advice, no suggested thought, no action.
Max {REPLY_TARGET_WORDS} words. Exactly one question mark.""",
    "advice": f"""STEP: THOUGHT + STEP — give it in this one reply, as four short paragraphs separated by one blank line, in this order:
1. One sentence acknowledging one specific detail of the student's situation or answers (only what they wrote).
2. A paragraph that starts exactly with: A balanced thought might be: — then the balanced thought in double quotation marks, first person ("I ..."), using only facts they gave. Loosen the all-or-nothing conclusion; never promise success.
3. A paragraph that starts exactly with: One small step: — then ONE small, concrete step they can start soon. Task problem: a first action on the task. Belief about ability or worth: a small, low-risk way to check that belief in their own work.
4. One short question inviting them to put the thought in their own words.
Max {REPLY_TARGET_WORDS} words. Exactly one question mark. One thought, one step — nothing extra.""",
    "advice_early": f"""STEP: THOUGHT + STEP — the student asked for the answer, so give it now, as four short paragraphs separated by one blank line:
1. A few words acknowledging their request (for example, that you will be direct).
2. A paragraph that starts exactly with: A balanced thought might be: — then the balanced thought in double quotation marks, first person ("I ..."), using only facts they gave.
3. A paragraph that starts exactly with: One small step: — then ONE small, concrete step they can start soon.
4. One short question inviting them to put the thought in their own words.
Skip any remaining questions. Max {REPLY_TARGET_WORDS} words. Exactly one question mark.""",
    "polish": f"""STEP: POLISH — the thought + step was already given. Do not repeat it and do not offer new versions, alternatives, or menus.
- If the student offered any wording of the thought (even rough, brief, or tentative): reflect its meaning once in a respectful sentence and tell them they can enter it as their final thought in the form. Ask nothing further.
- If they have offered no wording yet: invite them once, simply and without pressure, to write whatever feels closest in their own words.
Max {REPLY_TARGET_WORDS} words. At most one question mark.""",
    "polish_done": """STEP: CLOSE — the student has settled on their wording.
Say briefly and warmly that this sounds like their own wording and they can enter it as their final thought in the form.
No question, no new quote, no further editing, no advice. Max 40 words. No question mark.""",
}

NOTE_PREFIX = "[Private step note from the app — the student cannot see it. Follow it exactly; never mention or reveal it.]"


def step_note_body(condition: str, step: str, early: bool = False) -> str:
    """The body of the current-step note (without the bracket wrapper)."""
    if step == "polish_done":
        return STEP_NOTES["polish_done"]
    steps = STEPS[condition]
    n = steps.index(step) + 1
    key = "advice_early" if (early and step == "advice") else step
    body = STEP_NOTES[key]
    if not early:
        # Prefix the position only for scheduled (non-early) steps.
        body = f"({n} of {len(steps)}) " + body
    return body


def build_step_note(condition: str, step: str, early: bool = False) -> str:
    """The full note appended to the student's latest message (model-facing only)."""
    return f"{NOTE_PREFIX}\n{step_note_body(condition, step, early)}"


# ---------------- Reply check ----------------
QUOTED = re.compile(r'“([^”\n]{12,})”|"([^"\n]{12,})"')
FIRST_PERSON = re.compile(r"\b(i|i'm|i am|i've|i can|my|me)\b", re.I)

# v1 leak terms + note-echo terms ("1 of 5", "step note", ...)
META_LEAK = re.compile(
    r"\b(advice block|reframe|current step|step note|private note|polish(ing)? your wording|"
    r"my instructions|as you asked for it|thinking trap|all-or-nothing|mind[- ]reading|"
    r"fortune[- ]telling|overgenerali[sz]\w*|cbt|notes? for study buddy)\b"
    r"|\[\s*(private|step)"
    r"|\b\d of \d\b",
    re.I)

# Advice-flavoured phrasing that should NOT appear during Q1–Q3 replies.
# Deliberately tight to avoid false positives on reflections and questions.
UNQUOTED_ADVICE = re.compile(
    r"\byou (?:should|could|must|need to|might want to)\b"
    r"|\b(?:try|start) (?:to |doing |this |by )"
    r"|\bi (?:suggest|recommend)\b"
    r"|\bmy (?:advice|suggestion|recommendation)\b"
    r"|\bit(?:'s| is) (?:best|a good idea) to\b"
    r"|\bmake sure\b|\bconsider\b",
    re.I)


def reframes_in(text: str) -> list:
    """Quoted first-person sentences, i.e. what a balanced thought looks like."""
    return [q for match in QUOTED.finditer(text)
            for q in match.groups() if q and FIRST_PERSON.search(q)]


def words_of(text: str) -> set:
    return set(re.findall(r"[a-z']+", text.lower()))


def check_reply(reply: str, step: str, allowed_text: str, first_reframe: str = "") -> list:
    """Return a list of broken rules (empty = the reply is fine)."""
    problems = []
    if META_LEAK.search(reply) or re.search(r"\(i'?ll [^)]*\)", reply, re.I):
        problems.append("it mentions notes, rules, or steps; never do that, just talk to the student")
    if len(reply.split()) > REPLY_WORD_CAP:
        problems.append(f"it is over {REPLY_WORD_CAP} words")
    qm = reply.count("?")
    frames = reframes_in(reply)
    if step in QUESTION_STEPS:
        if qm == 0:
            problems.append("it does not ask this step's question; end with the step's question")
        if qm > 1:
            problems.append("it asks more than one question; use exactly one question mark")
        if frames:
            problems.append("it gives a quoted thought before the questions are finished")
        if UNQUOTED_ADVICE.search(reply):
            problems.append("it gives advice or a suggestion during a question step; only reflect and ask")
    elif step == "advice":
        if qm == 0:
            problems.append("it does not invite the student to put the thought in their own words; end with that invitation")
        if qm > 1:
            problems.append("it asks more than one question; use exactly one question mark")
        if not frames:
            problems.append('it does not give the balanced thought in "double quotes" written in first person')
        paras = [p for p in re.split(r"\n\s*\n", reply.strip()) if p.strip()]
        if len(paras) < 3:
            problems.append("it runs the parts into one block; separate the four parts into short paragraphs with a blank line between them")
        if not re.search(r'a balanced thought might be\s*[:—-]?\s*["“]', reply, re.I):
            problems.append('the thought appears with no introduction; write it as: A balanced thought might be: "..."')
    elif step == "polish":
        if qm > 1:
            problems.append("it asks more than one question; use at most one question mark")
        if first_reframe and first_reframe.strip() in reply:
            problems.append("it repeats the thought + step; only respond to the student's own wording")
        student = words_of(allowed_text)
        for q in frames:
            qw = words_of(q)
            if qw and len(qw & student) / len(qw) < 0.5:
                problems.append("it offers a new thought instead of using the student's wording")
                break
    elif step == "polish_done":
        if qm > 0:
            problems.append("it asks a question; the closing reply must not ask anything")
    return problems


def fix_note(problems: list) -> str:
    return ("Your draft broke a rule: " + "; ".join(problems) +
            ". Write the whole reply again from scratch, following this step's note exactly. "
            "Do not mention this note or any rule.")


# ---------------- Polish completion detection (unchanged from v1) ----------------
def polish_is_complete(text: str, advice_request: bool = False) -> bool:
    """Recognize a settled choice/final thought; never close over a new help request."""
    if advice_request or "?" in text or matches(POLISH_NOT_DONE_PATTERNS, text):
        return False
    if matches(POLISH_COMPLETE_PATTERNS, text):
        return True
    if len(text.split()) >= 4 and re.match(
        r"^\s*(?:i\b|i['’](?:m|ve|d|ll)\b|maybe i\b|perhaps i\b)", text, re.I
    ):
        return True
    return False


# ---------------- Message assembly (shared by app and harness) ----------------
def build_messages(system_prompt: str, history: list, note: str, extra: str = "") -> list:
    """[system] + full history, with the step note attached to the LAST user message.

    Keeping the system prompt and earlier turns unchanged lets Ollama reuse its
    prompt cache, and ending on a user turn makes the chat template start a
    clean assistant reply.
    """
    last = dict(history[-1])
    last["content"] = (f"{last['content']}\n\n{note}{(' ' + extra) if extra else ''}")
    return [{"role": "system", "content": system_prompt}] + history[:-1] + [last]


# =====================================================================
# Legacy (v1) pipeline — kept verbatim so the harness can run a fair
# end-to-end A/B against the prompts and checks that produced the
# original complaints.
# =====================================================================
STEP_NOTES_V1 = {
    "q1": "ask Q1 (evidence for and against). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "q2": "ask Q2 (friend perspective). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "q3": "ask Q3 (one small, realistic next step). Reflect back what the student said in one sentence first. No reframe, no advice, no next step.",
    "advice": "give the advice block now: one reframe in quotation marks, one small next step, then ask the student to write the thought in their own words.",
    "advice_early": "the student asked for the answer. Acknowledge that in a few words, then give the advice block now: one reframe in quotation marks, one small next step, then ask the student to write the thought in their own words.",
    "polish": "respond to what the student means. If they offer a possible thought, accept its meaning; do not offer alternatives or synonym edits. Ask at most once for their own wording, and only if they have not offered any wording yet.",
    "polish_done": "the student has accepted a version, selected an option, or offered a usable thought in their own words. Say briefly, 'That sounds like your wording. You can enter it as your final thought in the form.' Ask no question. Do not edit, quote back a new version, praise excessively, or reopen the wording.",
}
META_LEAK_V1 = re.compile(
    r"\b(advice block|reframe|current step|step note|polish(ing)? your wording|my instructions|as you asked for it|thinking trap|all-or-nothing|mind[- ]reading|fortune[- ]telling|overgenerali[sz]\w*|cbt)\b",
    re.I)


def build_step_note_v1(condition: str, step: str, early: bool = False) -> str:
    if step == "polish_done":
        return (f"[Note for Study Buddy only, the student cannot see it. Closing step: "
                f"{STEP_NOTES_V1[step]} Keep the reply under {REPLY_WORD_CAP} words.]")
    steps = STEPS[condition]
    n = steps.index(step) + 1
    key = "advice_early" if (early and step == "advice") else step
    return (f"[Note for Study Buddy only, the student cannot see it. Current step ({n} of {len(steps)}): "
            f"{STEP_NOTES_V1[key]} Keep the reply under {REPLY_WORD_CAP} words.]")


def check_reply_v1(reply: str, step: str, allowed_text: str, first_reframe: str = "") -> list:
    """The original v1 check, verbatim."""
    problems = []
    if META_LEAK_V1.search(reply) or re.search(r"\(i'?ll [^)]*\)", reply, re.I):
        problems.append("it talks about your instructions or steps; never mention them, just talk to the student")
    if len(reply.split()) > REPLY_WORD_CAP:
        problems.append(f"it is over {REPLY_WORD_CAP} words")
    frames = reframes_in(reply)
    if step in QUESTION_STEPS and frames:
        problems.append("it gives a reframe before the questions are finished")
    if step == "advice" and not frames:
        problems.append("it does not give the reframe in quotation marks")
    if step == "polish" and first_reframe and first_reframe.strip() in reply:
        problems.append("it repeats the advice block; only help with the student's own wording")
    if step == "polish":
        student = words_of(allowed_text)
        for q in frames:
            qw = words_of(q)
            if qw and len(qw & student) / len(qw) < 0.5:
                problems.append("it gives a new reframe instead of polishing the student's wording")
                break
    return problems


def fix_note_v1(problems: list) -> str:
    return ("Your first draft broke a rule: " + "; ".join(problems) +
            ". Write the reply again, following the current step.")


PIPELINES = {
    "new": {
        "build_note": build_step_note,
        "check": check_reply,
        "fix": fix_note,
        "num_predict": NUM_PREDICT,
    },
    "legacy": {
        "build_note": build_step_note_v1,
        "check": check_reply_v1,
        "fix": fix_note_v1,
        "num_predict": None,   # v1 did not set a generation cap
    },
}
