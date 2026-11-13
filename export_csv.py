"""Turn the chat logs (logs/*.jsonl) into one CSV with one row per chat.

Usage (from the chatbot folder):
    python export_csv.py                    # reads logs/, writes chat_summary.csv
    python export_csv.py logs chat_summary.csv

The .jsonl logs stay the raw record (full chat text). This CSV is for analysis.
A log file can hold more than one chat (for example a restarted test); each chat
has its own session_id and gets its own row. "attempt" counts them per participant
and round, so you can keep the right one.
"""
import csv
import json
import sys
from pathlib import Path

TIME_CAP_SEC = 10 * 60   # same as app.py

COLUMNS = [
    "participant", "cell", "round", "order", "condition", "group", "stressor_type",
    "session_id", "attempt", "model", "prompt_sha256",
    "chat_open_time", "first_message_time", "end_time", "end_reason", "complete",
    "open_to_first_message_sec", "duration_sec", "bot_time_sec", "participant_time_sec",
    "mean_reply_sec", "ended_after_cap",
    "turns", "participant_words",
    "advice_reply_no", "questions_before_advice", "early_advice",
    "answer_seeking_count", "replies", "replies_retried", "replies_failed_check",
    "replies_over_word_cap", "max_reply_words", "llm_errors", "crisis_pause",
]


def summarise(events: list) -> dict:
    setup = next((e for e in events if e["type"] == "setup"), events[0])
    end = next((e for e in events if e["type"] == "chat_end"), None)
    users = [e for e in events if e["type"] == "user"]
    replies = [e for e in events if e["type"] == "assistant"]
    first_msg = users[0]["elapsed_sec"] if users else None

    # End of the chat: the chat_end event, but never later than the 10-minute cap
    # (older app versions only noticed the cap on the next click, e.g. a chat left open).
    end_sec = end["elapsed_sec"] if end else events[-1]["elapsed_sec"]
    end_eff = min(end_sec, TIME_CAP_SEC)
    duration = round(end_eff - first_msg, 1) if first_msg is not None else 0

    # Bot time = from each student message to the reply after it.
    bot_time, last_user = 0.0, None
    for e in events:
        if e["type"] == "user":
            last_user = e["elapsed_sec"]
        elif e["type"] == "assistant" and last_user is not None:
            bot_time += min(e["elapsed_sec"], end_eff) - last_user
            last_user = None
    bot_time = round(max(bot_time, 0), 1)

    # The advice reply: the first reply on the advice step that was not flagged "advice_missing".
    advice_no = None
    for i, r in enumerate(replies):
        idx = events.index(r)
        missing = idx + 1 < len(events) and events[idx + 1]["type"] == "advice_missing"
        if r.get("step") == "advice" and not missing:
            advice_no = i + 1
            break

    return {
        "participant": setup.get("participant"), "cell": setup.get("cell"),
        "round": setup.get("round"), "order": setup.get("order"),
        "condition": setup.get("condition"), "group": setup.get("group"),
        "stressor_type": setup.get("stressor_type"), "session_id": setup.get("session_id"),
        "model": setup.get("model"), "prompt_sha256": setup.get("prompt_sha256"),
        "chat_open_time": setup["ts"],
        "first_message_time": users[0]["ts"] if users else "",
        "end_time": end["ts"] if end else "",
        "end_reason": end["reason"] if end else "no_end_logged",
        "complete": end is not None,
        "open_to_first_message_sec": first_msg if first_msg is not None else "",
        "duration_sec": duration,
        "bot_time_sec": bot_time,
        "participant_time_sec": round(duration - bot_time, 1),
        "mean_reply_sec": round(bot_time / len(replies), 1) if replies else "",
        "ended_after_cap": end_sec > TIME_CAP_SEC,
        "turns": len(users),
        "participant_words": sum(len(u["text"].split()) for u in users),
        "advice_reply_no": advice_no or "",
        "questions_before_advice": (advice_no - 1) if advice_no else "",
        "early_advice": any(r.get("early_advice") for r in replies),
        "answer_seeking_count": sum(bool(u.get("answer_seeking_flag")) for u in users),
        "replies": len(replies),
        "replies_retried": sum(bool(r.get("retried")) for r in replies),
        "replies_failed_check": sum(bool(r.get("check_failed")) for r in replies),
        "replies_over_word_cap": sum(bool(r.get("over_word_cap")) for r in replies),
        "max_reply_words": max((r.get("word_count", 0) for r in replies), default=0),
        "llm_errors": sum(e["type"] == "llm_error" for e in events),
        "crisis_pause": any(e["type"] == "crisis_pause" for e in events),
    }


def main() -> None:
    log_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("logs")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("chat_summary.csv")
    files = sorted(log_dir.glob("*.jsonl")) if log_dir.is_dir() else [log_dir]

    chats = {}   # session_id -> events, in file order
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                chats.setdefault(e["session_id"], []).append(e)

    rows = [summarise(ev) for ev in chats.values()]
    rows.sort(key=lambda r: (str(r["participant"]), r["round"] or 0, r["chat_open_time"]))
    seen = {}
    for r in rows:
        key = (r["participant"], r["round"])
        seen[key] = seen.get(key, 0) + 1
        r["attempt"] = seen[key]

    with out.open("w", newline="", encoding="utf-8-sig") as fh:   # utf-8-sig: Excel shows the text correctly
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} chats from {len(files)} log files -> {out}")


if __name__ == "__main__":
    main()
