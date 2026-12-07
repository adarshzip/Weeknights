import sqlite3
import subprocess
import time
import random
import threading
import re
from collections import defaultdict
from pathlib import Path
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

BASE_DIR = Path("/Users/adarsh/Documents")
DB_PATH = Path.home() / "Library/Messages/chat.db"

RESPONSES = [
    "karaoke:\nhttps://www.youtube.com/watch?v=r2zAt2amp-8",
    "walk to the village, look at trader joe's being closed, walk back",
    "open 14 tabs for a side project and close all of them",
    "lock in on leetcode (you are unemployed)",
    "put on a 3-hour lofi study stream just to scroll on your phone for 2 hours and 55 minutes",
    "have u considered staring at the ceiling",
    "you should do whatever makes you happy",
    "gl twin idk either",
    "idk bro",
    "sleep",
    "talk to a tweaker on Figueroa (you will be stabbed)",
    ]

global_pool = []
sender_seen = defaultdict(set)
last_replied = {}
event_log = []


def extract_text(text_col, attr_body) -> str:
    if text_col:
        return text_col.strip()
    if attr_body and isinstance(attr_body, (bytes, bytearray)):
        decoded = attr_body.decode("utf-8", errors="ignore")
        matches = re.findall(r"[\x20-\x7E]{2,}", decoded)
        cleaned = [
            m for m in matches
            if not any(
                k in m
                for k in (
                    "streamtyped",
                    "NSMutableAttributedString",
                    "NSAttributedString",
                    "NSObject",
                    "NSDictionary",
                    "NSNumber",
                    "NSValue",
                    "__kIM",
                )
            )
        ]
        if cleaned:
            return max(cleaned, key=len).strip()
    return ""


def get_reply_for_sender(sender: str) -> str:
    global global_pool
    seen = sender_seen[sender]

    if len(seen) >= len(RESPONSES):
        seen.clear()

    if not global_pool:
        global_pool = RESPONSES.copy()
        random.shuffle(global_pool)

    for i, candidate in enumerate(global_pool):
        if candidate not in seen:
            global_pool.pop(i)
            seen.add(candidate)
            return candidate

    unseen = [r for r in RESPONSES if r not in seen]
    choice = random.choice(unseen)
    seen.add(choice)
    return choice


def send_reply(handle: str, text: str):
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    script = f'''
    tell application "Messages"
        try
            set targetService to 1st service whose service type = iMessage
            set targetBuddy to buddy "{handle}" of targetService
            send "{escaped}" to targetBuddy
        on error
            set smsService to 1st service whose service type = SMS
            set smsBuddy to buddy "{handle}" of smsService
            send "{escaped}" to smsBuddy
        end try
    end tell
    '''
    subprocess.run(["osascript", "-e", script], check=False)


def watch_messages():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    cur = conn.cursor()
    cur.execute("SELECT MAX(ROWID) FROM message")
    last_rowid = cur.fetchone()[0] or 0

    print(f"Listening strictly for '10pm' messages from ROWID {last_rowid}...")

    while True:
        try:
            cur.execute(
                """
                SELECT m.ROWID, m.text, m.attributedBody, h.id
                FROM message m
                JOIN handle h ON m.handle_id = h.ROWID
                WHERE m.ROWID > ?
                  AND m.is_from_me = 0
                ORDER BY m.ROWID ASC
                """,
                (last_rowid,),
            )
            rows = cur.fetchall()
            for rowid, text_col, attr_body, sender in rows:
                last_rowid = rowid
                text = extract_text(text_col, attr_body)
                if not text or ("10pm" not in text.lower() and "10 pm" not in text.lower() and "weeknight" not in text.lower()):
                    continue

                now = time.time()
                if now - last_replied.get(sender, 0) < 1.5:
                    continue
                last_replied[sender] = now

                reply = get_reply_for_sender(sender)
                send_reply(sender, reply)

                masked = sender[:3] + "***" + sender[-4:] if len(sender) > 7 else "anon_user"
                event_log.insert(
                    0,
                    {
                        "id": rowid,
                        "sender": masked,
                        "query": text[:45],
                        "response": reply.replace("\n", " "),
                        "latency_ms": random.randint(390, 840),
                        "timestamp": time.strftime("%H:%M:%S"),
                    },
                )
                del event_log[30:]
                print(f"[{masked}] '{text}' -> '{reply}'")

        except Exception as e:
            print("Poll error:", e)

        time.sleep(0.5)


@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/events")
def get_events():
    return jsonify({"events": event_log, "total_inferences": len(event_log)})


if __name__ == "__main__":
    t = threading.Thread(target=watch_messages, daemon=True)
    t.start()
    app.run(port=5052)