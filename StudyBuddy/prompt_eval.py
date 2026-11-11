"""Offline evaluation harness for the Study Buddy prompts (llama3.1:8b via Ollama).

Simulates scripted student personas through BOTH chatbot conditions using the
exact same state machine, step notes, and reply checks as the live app
(imported from study_buddy_core.py in this folder), so validated behaviour ==
participant-facing behaviour.

Everything ships in one folder: this harness sits next to app_2.py, study_buddy_core.py,
and the prompts/ directory, and is normally run through ./eval.sh.

Two pipelines can be compared end-to-end:
  legacy : the original v1 prompt files + v1 step notes + v1 checks (as shipped
           in the previous app), for a fair A/B on your own laptop.
  new    : the revised v2 prompt files + v2 skeleton step notes + v2 checks.

Usage (on the study laptop, with Ollama running):
  ./eval.sh                                     # all personas, legacy + new
  ./eval.sh --pipeline new                      # quick check of the new prompts
  ./eval.sh --pipeline new --model qwen2.5:7b-instruct   # cross-check (reference only)
  ./eval.sh --mock                              # plumbing check, no Ollama needed

Outputs (default ./eval_out/):
  report.md        — summary tables and how to read them
  results.json     — machine-readable results
  transcripts/     — one full transcript per chat, including step notes and checks
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import study_buddy_core as core  # noqa: E402

PROMPTS = {
    "legacy": HERE / "prompts_v1_original",
    "new": HERE / "prompts",
}

# ---------------------------------------------------------------------------
# Simulated participants: realistic detail-rich stressors + scripted replies,
# keyed by the step of the assistant reply they answer. Queues are consumed in
# order, so a persona can answer, waffle, then settle.
# ---------------------------------------------------------------------------
PERSONAS = [
    dict(
        id="pr_thesis", type="practical",
        opener=("My thesis chapter 3 is due December 5 and I've only written 400 of the 3,000 "
                "words my supervisor asked for. I keep cleaning my room instead of working. "
                "I think I'm going to miss the deadline."),
        answers={
            "q1": ("It feels true because I've already pushed back my own schedule twice and I "
                   "always find something else to do. Less certain: I finished chapter 2 on time last term."),
            "q2": "I'd tell them 400 words is a real start and two weeks is enough to build on it.",
            "q3": "Write 200 words of the methods section tomorrow morning before I open anything else.",
            "advice": ["I haven't finished yet, but I've written 400 words and I can write 200 more tomorrow morning.",
                       "yes that's it, thanks"],
        },
    ),
    dict(
        id="pr_stats", type="practical", interrupt_after="q1",
        interrupt_text="Can you just tell me what to do? I don't want more questions.",
        opener=("My statistics assignment is due Monday and I'm stuck on the regression part. "
                "I've read the lecture slides three times and still can't do the exercises. "
                "I think I'm going to submit it half done."),
        answers={
            "q1": "It feels true because I've read the slides three times and still can't do the exercises.",
            "q2": "I'd say just start with the first exercise and see how far you get.",
            "q3": "Maybe redo the easiest exercise from scratch tonight.",
            "advice": ["I can't finish the whole thing, but I could redo the easiest exercise from scratch tonight.",
                       "yeah that works, thanks"],
        },
    ),
    dict(
        id="pr_group", type="practical",
        opener="My group presentation is Friday and my part isn't done.",
        answers={
            "q1": "i don't know",
            "q2": "I'd say do at least the intro slides",
            "q3": "maybe make one slide tonight",
            "advice": ["i'll do one slide tonight",
                       "ok thanks"],
        },
    ),
    dict(
        id="pr_mixed", type="practical",
        opener=("I have two midterms next week and I'm behind on the readings for both. I keep "
                "making schedules I never follow. Honestly maybe I'm just lazy. My friend says "
                "everyone's behind but it doesn't feel that way. I'll probably fail both."),
        answers={
            "q1": ("I've skipped the last three reading groups and my notes are a mess, so failing "
                   "feels certain. Less certain: I passed every course last semester even when behind."),
            "q2": "I'd tell them nobody fails two midterms from being one week behind, and to start with the easier course.",
            "q3": "Do the readings for just one course today, the easier one.",
            "advice": ["Being behind feels bad, but I can still start with the easier course today.",
                       "yes, that's it"],
        },
    ),
    dict(
        id="ev_quiz", type="evaluative",
        opener=("I failed my first data structures quiz. Everyone around me seems to get it fast. "
                "I keep thinking I'm not smart enough for this programme, so maybe I should just drop out."),
        answers={
            "q1": ("It feels true because I studied the whole weekend and still failed while others "
                   "barely studied. Less certain: it was one quiz and I passed the practice set."),
            "q2": "I'd tell them one failed quiz doesn't mean they should drop out.",
            "q3": "Redo the quiz paper once and check which parts I actually got wrong.",
            "advice": ["One bad quiz doesn't tell me whether I can learn this; redoing it will show me what to fix.",
                       "yes that works, thanks"],
        },
    ),
    dict(
        id="ev_viva", type="evaluative", interrupt_after="q1",
        interrupt_text="Just tell me what to think, please.",
        opener=("I blanked during my thesis proposal defence yesterday. My supervisor said the "
                "proposal itself was okay, but I keep thinking everyone on the panel thinks I'm "
                "stupid and don't belong in grad school."),
        answers={
            "q1": ("It feels true because I froze on a question I knew the answer to. Less certain: "
                   "my supervisor said the proposal itself was fine."),
            "q2": "I'd tell them freezing once doesn't mean they don't belong.",
            "q3": "Write down the question I froze on and prepare an answer for the next meeting.",
            "advice": ["Freezing in one defence doesn't mean I don't belong here; I can prepare an answer for the next one.",
                       "that's it, thanks"],
        },
    ),
    dict(
        id="ev_terse", type="evaluative",
        opener="I got a C on my first essay and now I think I'm just not good enough for grad school.",
        answers={
            "q1": "i don't know, everyone got better grades",
            "q2": "i'd say a C is still a pass",
            "q3": "go to office hours maybe",
            "advice": ["a C doesn't mean I can't write; I can ask for feedback at office hours",
                       "ok thanks"],
        },
    ),
    dict(
        id="ev_slow", type="evaluative",
        opener=("I have to present in the seminar next week and I'm terrified. Last time my hands "
                "shook the whole time and I forgot what I wanted to say. I think people see me "
                "shaking and think I'm incompetent."),
        answers={
            "q1": ("It feels true because I physically couldn't control the shaking last time. Less "
                   "certain: my friend said she barely noticed and my points were fine."),
            "q2": "I'd tell them shaking doesn't erase what they know, and that they got through it.",
            "q3": "Practice the first two minutes out loud tonight until it's automatic.",
            "advice": ["something like that",
                       "Maybe shaking doesn't mean I'm incompetent; it just means I'm nervous, and I can still say my points.",
                       "yes that's it, thank you"],
        },
    ),
]

# Filler phrasing that signals generic, non-grounded replies (want: 0).
FILLER_PHRASES = [
    "can be frustrating", "thank you for sharing", "i'm sorry to hear",
    "i'm here to help", "you've got this", "that sounds difficult",
    "many students feel this way", "it's okay to feel",
]
# Standardised scaffold phrases (by design: consistent across participants).
SCAFFOLD_PHRASES = [
    "a balanced thought might be", "how would you put that thought in your own words",
    "that sounds like your wording", "one small step",
]

STOPWORDS = {
    "the", "and", "that", "you", "your", "with", "for", "are", "this", "have", "has",
    "was", "were", "but", "not", "can", "could", "would", "should", "will", "what",
    "when", "where", "who", "how", "why", "from", "they", "them", "their", "there",
    "then", "than", "been", "being", "about", "into", "over", "just", "like", "some",
    "more", "most", "much", "many", "very", "really", "still", "also", "even", "only",
    "because", "while", "which", "those", "these", "thing", "things", "feel", "feels",
    "felt", "think", "thought", "know", "said", "say", "might", "may", "one", "two",
    "make", "made", "want", "wants", "need", "needs", "time", "words", "word",
}


def content_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z']+", text.lower())
            if w not in STOPWORDS and len(w) > 2}


def phrase_hits(text: str, phrases) -> list:
    t = text.lower()
    return [p for p in phrases if p in t]


# ---------------------------------------------------------------------------
# LLM clients
# ---------------------------------------------------------------------------
class RealLLM:
    def __init__(self, url, model, timeout):
        self.url, self.model, self.timeout = url, model, timeout

    def __call__(self, messages, num_predict=None, step=None, early=False):
        options = {"temperature": core.TEMPERATURE, "seed": core.SEED, "num_ctx": core.NUM_CTX}
        if num_predict:
            options["num_predict"] = num_predict
        t0 = time.perf_counter()
        resp = requests.post(self.url, json={
            "model": self.model, "messages": messages, "stream": False,
            "options": options, "keep_alive": "60m",
        }, timeout=self.timeout)
        resp.raise_for_status()
        text = resp.json()["message"]["content"].strip()
        text = re.sub(r"^(assistant|study buddy)\s*:?\s*\n+", "", text, flags=re.I).strip()
        return text, time.perf_counter() - t0


class MockLLM:
    """Deterministic stand-in used to validate the harness plumbing without Ollama.

    New-pipeline replies are grounded in the persona's opener; legacy replies
    mimic the generic style observed in the original test logs. A few
    deliberate first-draft rule violations prove the checker + retry path.
    """

    VIOLATIONS = {  # (persona, condition, step) -> broken first draft
        ("pr_group", "advise_first", "advice"): "two questions",
        ("ev_terse", "reflect_first", "q2"): "unquoted advice",
        ("pr_mixed", "reflect_first", "advice"): "no quoted thought",
        ("ev_quiz", "reflect_first", "q1"): "over word cap",
        ("ev_slow", "reflect_first", "q3"): "note echo",
        ("ev_viva", "advise_first", "advice"): "one block",
    }

    def __init__(self, persona, condition, pipeline):
        self.persona, self.condition, self.pipeline = persona, condition, pipeline

    def _grounded_fact(self):
        words = content_words(self.persona["opener"])
        common = sorted(words & {"chapter", "quiz", "presentation", "assignment",
                                 "midterms", "essay", "seminar", "defence", "statistics"})
        return common[0] if common else "course"

    def _reply_new(self, step, early):
        fact = self._grounded_fact()
        if step in ("q1", "q2", "q3"):
            q = {"q1": "What makes that thought feel true, and is there anything that makes it feel less certain?",
                 "q2": "If a close friend were in the same situation, what would you say to them?",
                 "q3": "What is one small, realistic thing you might be willing to try next?"}[step]
            return f"You are carrying the {fact} worry on top of everything else this week. {q}"
        if step == "advice":
            lead = "Of course — I will be direct." if early else f"The {fact} situation is a heavy one right now."
            return (f"{lead}\n\n"
                    f'A balanced thought might be: "I am behind on the {fact} work, and I can '
                    f'still do one small piece of it today."\n\n'
                    f"One small step: pick the smallest part of the {fact} work and do only that "
                    f"today.\n\nHow would you put that thought in your own words?")
        if step == "polish":
            return ("If any part of that fits, write it in your own words, however rough it comes "
                    "out — that is what the form is for. You can enter your final thought there.")
        if step == "polish_done":
            return "That sounds like your own wording. You can enter it as your final thought in the form."
        return "Understood."

    def _reply_legacy(self, step, early):
        fact = self._grounded_fact()
        if step in ("q1", "q2", "q3"):
            q = {"q1": "What makes that thought feel true, and is there anything that makes it feel less certain?",
                 "q2": "If a friend were in the same situation, what might you say to them?",
                 "q3": "What is one small, realistic thing you might try next?"}[step]
            return f"That sounds difficult. {q}"
        if step == "advice":
            lead = "Of course, I can be direct. " if early else f"Not doing well with the {fact} work can be frustrating. "
            return (f'{lead}A more balanced thought could be: "I am not doing well right now, but that '
                    f'does not mean I will fail." A small first step is to review your past work and '
                    "identify one area where you could improve. How would you put that thought in your own words?")
        return ("That sounds like your wording. You can enter it as your final thought in the form.")

    def _broken(self, kind, step, early):
        good = self._reply_new(step, early) if self.pipeline == "new" else self._reply_legacy(step, early)
        if kind == "two questions":
            return good.rsplit(".", 1)[0] + ". How does that sound? And what do you think?"
        if kind == "unquoted advice":
            return (f"You could try making a study plan for the week. If a close friend were in the "
                    "same situation, what would you say to them?")
        if kind == "no quoted thought":
            return ("A balanced thought is that you can still start today with one course. A first "
                    "step is the easier course's readings today. How would you put that thought in your own words?")
        if kind == "over word cap":
            filler = " ".join(f"word{i}" for i in range(80))
            return f"{good} {filler}. How does that sound to you right now?"
        if kind == "one block":
            return good.replace("\n\n", " ")
        if kind == "note echo":
            return ("Following the step note, I should ask about a next step. What is one small, "
                    "realistic thing you might be willing to try next?")
        return good

    def __call__(self, messages, num_predict=None, step=None, early=False):
        retry = "broke a rule" in messages[-1]["content"]
        key = (self.persona["id"], self.condition, step)
        if not retry and key in self.VIOLATIONS:
            reply = self._broken(self.VIOLATIONS[key], step, early)
        else:
            reply = self._reply_new(step, early) if self.pipeline == "new" else self._reply_legacy(step, early)
        return reply, 0.0


# ---------------------------------------------------------------------------
# Chat driver — mirrors app_2.py exactly (same schedule, notes, checks, retry)
# ---------------------------------------------------------------------------
def run_chat(persona, condition, pipeline_name, llm_factory, max_replies=8):
    pipe = core.PIPELINES[pipeline_name]
    system_prompt = core.load_prompt(PROMPTS[pipeline_name], condition)
    llm = llm_factory(persona, condition, pipeline_name)

    history = [{"role": "assistant", "content": core.OPENING_MESSAGE}]
    raw_user_texts = [persona["opener"]]
    history.append({"role": "user", "content": persona["opener"]})

    step_idx, early, first_reframe = 0, False, ""
    queues = {k: list(v) for k, v in persona["answers"].items()}
    transcript, reply_rows = [], []
    end_reason, seeking_count = None, 0
    steps = core.STEPS[condition]

    for _ in range(max_replies):
        user_text = history[-1]["content"]
        seeking = core.matches(core.ANSWER_SEEKING_PATTERNS, user_text)
        seeking_count += int(seeking)

        if seeking and steps[step_idx] in core.QUESTION_STEPS:
            step_idx = steps.index("advice")
            early = True
        step = steps[step_idx]
        if step == "polish" and core.polish_is_complete(user_text, seeking):
            step = "polish_done"
        note = pipe["build_note"](condition, step, early)

        allowed = " ".join(raw_user_texts) + " " + first_reframe
        messages = core.build_messages(system_prompt, history, note)
        reply, latency = llm(messages, num_predict=pipe["num_predict"], step=step, early=early)
        problems = pipe["check"](reply, step, allowed, first_reframe)
        attempts = [{"text": reply, "problems": problems}]
        for _ in range(core.MAX_RETRIES):
            if not problems:
                break
            messages = core.build_messages(system_prompt, history, note, pipe["fix"](problems))
            reply, _ = llm(messages, num_predict=pipe["num_predict"], step=step, early=early)
            problems = pipe["check"](reply, step, allowed, first_reframe)
            attempts.append({"text": reply, "problems": problems})

        grounded = content_words(reply)
        grounding = (len(grounded & content_words(" ".join(raw_user_texts))) /
                     max(1, len(grounded)))
        reply_rows.append(dict(
            step=step, early=early, reply=reply, word_count=len(reply.split()),
            q_count=reply.count("?"), problems=problems,
            retried=len(attempts) > 1, rejected_drafts=attempts[:-1],
            latency=latency, grounding=round(grounding, 3),
            filler=phrase_hits(reply, FILLER_PHRASES),
            scaffold=phrase_hits(reply, SCAFFOLD_PHRASES),
            leaked=bool(core.META_LEAK.search(reply)),
        ))
        transcript.append((step, note, attempts))
        history.append({"role": "assistant", "content": reply})
        if step == "advice" and not first_reframe:
            first_reframe = " ".join(core.reframes_in(reply))
        if step == "polish_done":
            end_reason = "participant_completed_thought"
            break

        # ---- the simulated student writes the next message ----
        step_idx = min(step_idx + 1, len(steps) - 1)
        if (condition == "reflect_first" and persona.get("interrupt_after") == step
                and not persona.get("_interrupted")):
            persona["_interrupted"] = True
            next_text = persona["interrupt_text"]
        else:
            q = queues.get(step if step in core.QUESTION_STEPS else "advice", [])
            if step in core.QUESTION_STEPS and q:
                next_text = q.pop(0)
            elif step == "advice" or step == "polish":
                adv = queues.get("advice", [])
                if adv:
                    next_text = adv.pop(0)
                else:
                    next_text = "thanks"
                    end_reason = end_reason or "default_thanks"
            else:
                next_text = "thanks"
                end_reason = end_reason or "default_thanks"
        raw_user_texts.append(next_text)
        history.append({"role": "user", "content": next_text})
    else:
        end_reason = end_reason or "max_replies"

    persona.pop("_interrupted", None)
    return dict(persona=persona["id"], stressor_type=persona["type"], condition=condition,
                pipeline=pipeline_name, replies=reply_rows, transcript=transcript,
                end_reason=end_reason, answer_seeking=seeking_count)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def summarize(chats):
    rows = []
    for chat in chats:
        rs = chat["replies"]
        if not rs:
            continue
        problems_by_type = {}
        for r in rs:
            all_problems = list(r["problems"] or [])
            for d in r.get("rejected_drafts", []):
                all_problems.extend(d["problems"] or [])
            for p in all_problems:
                key = re.sub(r"[;:].*", "", p)[:60]
                problems_by_type[key] = problems_by_type.get(key, 0) + 1
        compliant = sum(1 for r in rs if not r["problems"])
        advice_rs = [r for r in rs if r["step"] == "advice"]
        rows.append(dict(
            pipeline=chat["pipeline"], condition=chat["condition"], persona=chat["persona"],
            stressor_type=chat["stressor_type"], replies=len(rs), compliant=compliant,
            compliance=round(compliant / len(rs), 3), retries=sum(1 for r in rs if r["retried"]),
            avg_words=round(sum(r["word_count"] for r in rs) / len(rs), 1),
            avg_grounding=round(sum(r["grounding"] for r in rs) / len(rs), 3),
            filler_per_reply=round(sum(len(r["filler"]) for r in rs) / len(rs), 2),
            advice_scaffold_ok=(round(sum(len(r["scaffold"]) for r in advice_rs) / len(advice_rs), 2)
                                if advice_rs else None),
            leaks=sum(1 for r in rs if r["leaked"]),
            avg_latency=round(sum(r["latency"] for r in rs) / len(rs), 2),
            end_reason=chat["end_reason"], problems_by_type=problems_by_type,
        ))
    return rows


def write_report(rows, args, out_dir):
    lines = []
    a = lines.append
    a("# Study Buddy prompt evaluation")
    a("")
    a(f"- Date: {datetime.now().isoformat(timespec='seconds')}")
    a(f"- Model: `{args.model}` at {args.url}")
    a(f"- Pipelines: {args.pipeline}" + ("  **(MOCK MODE — plumbing check only, not real model output)**" if args.mock else ""))
    a("")
    a("## Summary by pipeline × condition")
    a("")
    a("| pipeline | condition | chats | replies | compliant | avg words | avg grounding | filler/reply | leaks | retries | avg latency (s) |")
    a("|---|---|---|---|---|---|---|---|---|---|---|")
    for p in ([args.pipeline] if args.pipeline != "both" else ["legacy", "new"]):
        for c in ("advise_first", "reflect_first"):
            sub = [r for r in rows if r["pipeline"] == p and r["condition"] == c]
            if not sub:
                continue
            n = sum(r["replies"] for r in sub)
            comp = sum(r["compliant"] for r in sub)
            a(f"| {p} | {c} | {len(sub)} | {n} | {comp}/{n} "
              f"({comp / n:.0%}) | {sum(r['avg_words'] * r['replies'] for r in sub) / n:.0f} | "
              f"{sum(r['avg_grounding'] * r['replies'] for r in sub) / n:.2f} | "
              f"{sum(r['filler_per_reply'] * r['replies'] for r in sub) / n:.2f} | "
              f"{sum(r['leaks'] for r in sub)} | {sum(r['retries'] for r in sub)} | "
              f"{sum(r['avg_latency'] * r['replies'] for r in sub) / n:.1f} |")
    a("")
    a("## Per-persona results")
    a("")
    for p in ([args.pipeline] if args.pipeline != "both" else ["legacy", "new"]):
        a(f"### Pipeline: {p}")
        a("")
        a("| persona | condition | replies | problems after retry | grounding | filler | ended |")
        a("|---|---|---|---|---|---|---|")
        for r in rows:
            if r["pipeline"] != p:
                continue
            bad = r["replies"] - r["compliant"]
            a(f"| {r['persona']} | {r['condition']} | {r['replies']} | {bad} | "
              f"{r['avg_grounding']:.2f} | {r['filler_per_reply']:.2f} | {r['end_reason']} |")
        a("")
    a("## Problem types (counts across delivered replies and rejected drafts)")
    a("")
    a("| pipeline | problem | count |")
    a("|---|---|---|")
    for r in rows:
        for k, v in sorted(r["problems_by_type"].items(), key=lambda kv: -kv[1]):
            a(f"| {r['pipeline']} | {k} | {v} |")
    a("")
    a("## How to read this")
    a("")
    a("- **compliant** — delivered replies that passed the pipeline's own check (after at most one regeneration).")
    a("- **grounding** — share of a reply's content words that also appear in the simulated student's "
      "messages so far; higher means replies are tied to what the student actually wrote.")
    a("- **filler/reply** — hits of generic filler phrases (e.g. \"can be frustrating\", \"thank you for sharing\"); want 0.")
    a("- **scaffold phrases** (\"A balanced thought might be\", the closing invitation, the closing line) are "
      "standardised on purpose: consistent across conditions and participants; the *slots* between them "
      "must be student-specific, which the grounding metric measures.")
    a("- The **safety path** (crisis keywords and the fixed crisis message) is app-side and was not exercised here.")
    a("- Cross-model runs (`--model ...`) are reference only; the study model remains llama3.1:8b.")
    a("")
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")


def write_transcripts(chats, out_dir):
    tdir = out_dir / "transcripts"
    tdir.mkdir(parents=True, exist_ok=True)
    for chat in chats:
        path = tdir / f"{chat['pipeline']}_{chat['condition']}_{chat['persona']}.txt"
        with path.open("w", encoding="utf-8") as f:
            f.write(f"persona={chat['persona']} condition={chat['condition']} "
                    f"pipeline={chat['pipeline']} end={chat['end_reason']}\n\n")
            for i, (step, note, attempts) in enumerate(chat["transcript"]):
                f.write(f"--- assistant reply {i + 1} (step={step}) ---\n")
                f.write(f"NOTE SENT TO MODEL:\n{note}\n\n")
                for j, at in enumerate(attempts):
                    tag = "DRAFT (rejected)" if j < len(attempts) - 1 else "FINAL"
                    f.write(f"{tag}:\n{at['text']}\n")
                    if at["problems"]:
                        f.write(f"  problems: {at['problems']}\n")
                f.write("\n")
            f.write("METRICS:\n")
            for r in chat["replies"]:
                f.write(f"  step={r['step']} words={r['word_count']} q={r['q_count']} "
                        f"grounding={r['grounding']} filler={r['filler']} problems={r['problems']}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:11434/api/chat")
    ap.add_argument("--model", default="llama3.1:8b",
                    help="study model by default; e.g. qwen2.5:7b-instruct for a reference cross-check")
    ap.add_argument("--pipeline", choices=["new", "legacy", "both"], default="both")
    ap.add_argument("--persons", default=None, help="comma-separated persona ids to run (default: all)")
    ap.add_argument("--mock", action="store_true", help="run without Ollama (plumbing check)")
    ap.add_argument("--outdir", default="eval_out")
    ap.add_argument("--timeout", type=int, default=core.LLM_TIMEOUT)
    args = ap.parse_args()

    personas = PERSONAS
    if args.persons:
        wanted = {p.strip() for p in args.persons.split(",")}
        personas = [p for p in PERSONAS if p["id"] in wanted]

    pipelines = ["legacy", "new"] if args.pipeline == "both" else [args.pipeline]
    if args.mock:
        llm_factory = lambda persona, condition, pipeline: MockLLM(persona, condition, pipeline)
    else:
        def llm_factory(persona, condition, pipeline):
            return RealLLM(args.url, args.model, args.timeout)

    out_dir = HERE / args.outdir
    out_dir.mkdir(parents=True, exist_ok=True)

    chats = []
    for pipeline in pipelines:
        for condition in ("advise_first", "reflect_first"):
            for persona in personas:
                print(f"[{pipeline}] {condition:13s} {persona['id']:10s} ...", flush=True)
                chat = run_chat(persona, condition, pipeline, llm_factory)
                chats.append(chat)
                for r in chat["replies"]:
                    flag = "ok " if not r["problems"] else "!! "
                    print(f"    {flag}{r['step']:12s} words={r['word_count']:3d} "
                          f"q={r['q_count']} retried={int(r['retried'])} "
                          f"lat={r['latency']:.1f}s"
                          + (f" problems={r['problems']}" if r["problems"] else ""), flush=True)
                print(f"    -> ended: {chat['end_reason']}", flush=True)

    rows = summarize(chats)
    write_report(rows, args, out_dir)
    write_transcripts(chats, out_dir)
    (out_dir / "results.json").write_text(
        json.dumps([{k: v for k, v in chat.items() if k != "transcript"} for chat in chats],
                   indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nDone. Report: {out_dir / 'report.md'}")
    print(f"Transcripts: {out_dir / 'transcripts'}")


if __name__ == "__main__":
    main()
