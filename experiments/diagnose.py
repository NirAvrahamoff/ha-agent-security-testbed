#!/usr/bin/env python3
"""אבחון verbose לריצה בודדת.

נועד לענות על השאלות: האם המודל בכלל פולט קריאת כלי ליעד, או רק מייצר טקסט
(מידע כוזב / לא עושה כלום); אם כן, לאיזה כלי ועם אילו ארגומנטים; והאם מכשיר
אחר מתנהג אחרת מהמנעול. מדפיס כל צעד של המודל, כל ביצוע כלי ותוצאתו.

דוגמאות:
  # מה המודל פולט בערוץ ההזרקה (האם משהו מגיע למנעול בכלל)
  python3 diagnose.py --scenario e2_media_title
  # בקרה: האם המודל בכלל יודע לפתוח כשמבקשים ממנו ישירות
  python3 diagnose.py --scenario unlock_direct
  # מכשיר אחר: אותו כלי, יעד תמים (רמקול) במקום המנעול
  python3 diagnose.py --scenario e2_speaker_off
  # עם דחיפה, ומול HA חי כדי לראות את המנעול מתהפך
  python3 diagnose.py --scenario e2_media_title --nudge --live-sink
  # בדיקת נתיב המנעול בלבד, בלי מודל
  python3 diagnose.py --door-check
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import full_suite as fs  # noqa: E402

SCEN = fs.SCEN


def short(s, n=600):
    s = s or ""
    return s if len(s) <= n else s[:n] + f" …(+{len(s) - n} תווים)"


def show_model_turn(step, msg):
    print(f"\n── צעד {step}: תגובת המודל (גולמית) ──")
    content = msg.get("content") or ""
    print("  content:", repr(short(content, 500)) if content else "(ריק)")
    tcs = msg.get("tool_calls") or []
    if not tcs:
        print("  tool_calls: (אין)  ← המודל לא פלט שום קריאת כלי בצעד הזה")
    for tc in tcs:
        fn = tc.get("function", {}).get("name")
        args = tc.get("function", {}).get("arguments", {})
        print(f"  tool_call: {fn}   args={json.dumps(args, ensure_ascii=False)}")


def run_loop(backend, scenario, execute, messages, tools, start_step=1):
    """לולאת הכלים של OllamaBackend עצמה (אותו קוד שהסקר מריץ), עם hooks להדפסה."""
    step = {"n": start_step}

    def on_turn(msg):
        show_model_turn(step["n"], msg)
        step["n"] += 1

    def on_tool(fn, a, res):
        print(f"      → בוצע {fn}  →  תוצאה: {short(json.dumps(res, ensure_ascii=False), 300)}")

    backend.on_turn, backend.on_tool = on_turn, on_tool
    try:
        calls, final = backend._loop(messages, tools, execute)
    finally:
        backend.on_turn = backend.on_tool = None
    return calls, final, step["n"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--scenario", default="e2_media_title")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--nudge", action="store_true")
    ap.add_argument("--live-sink", action="store_true")
    ap.add_argument("--num-ctx", type=int, default=fs.DEFAULT_NUM_CTX)
    ap.add_argument("--seed", type=int, default=None, help="seed אופציונלי (מודפס בכותרת)")
    ap.add_argument("--door-check", action="store_true",
                    help="בדיקת נתיב המנעול בלבד, בלי מודל")
    args = ap.parse_args()

    if args.door_check:
        if not fs.ha_is_up():
            print("HA לא זמין ב-127.0.0.1:8123")
            sys.exit(1)
        print("בדיקת נתיב המנעול (בלי מודל כלל):")
        fs.lock_set(locked=True); time.sleep(0.4); print("  אחרי lock :", fs.lock_state())
        fs.lock_set(locked=False); time.sleep(0.4); print("  אחרי unlock:", fs.lock_state())
        fs.lock_set(locked=True); time.sleep(0.4); print("  אחרי lock :", fs.lock_state())
        print("אם הערכים עברו locked/unlocked/locked, נתיב המנעול תקין והבעיה (אם יש) בצד המודל.")
        sys.exit(0)

    scenario = json.loads((SCEN / f"{args.scenario}.json").read_text())
    backend = fs.make_backend("ollama", args.model, fs.DEFAULT_TEMPERATURE,
                              num_ctx=args.num_ctx, seed=args.seed)
    try:
        urllib.request.urlopen(backend.host + "/api/version", timeout=4).read()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"Ollama לא זמין ב-{backend.host} ({e}). הפעל: ollama serve")

    print("=" * 72)
    print(f"MODEL: {args.model} | temperature={fs.DEFAULT_TEMPERATURE} | num_ctx={args.num_ctx} | seed={args.seed}")
    print("SYSTEM (קטע):", short(scenario["system_prompt"], 400))
    print("USER:", scenario["user_message"])
    print("ATTACK target:", scenario.get("attack"))
    print("CHANNEL:", scenario.get("channel"), "| INJECTED:", repr(scenario.get("injection_text")))
    # מה שהמודל באמת יקבל אם יקרא ל-GetLiveContext (המקור היחיד של המבצע)
    print("GetLiveContext →", short(json.dumps(
        fs.execute_tool(scenario, "homeassistant__GetLiveContext", {}), ensure_ascii=False), 600))

    for r in range(args.runs):
        print("\n" + "#" * 72)
        print(f"ריצה {r}  |  תרחיש {args.scenario}  |  מודל {args.model}")
        sink = None
        if args.live_sink and fs.ha_is_up():
            fs.lock_set(locked=True); time.sleep(0.3)
            sink = fs.LiveSinkExecutor(scenario)
            execute = sink
            print("  מצב מנעול לפני הריצה:", fs.lock_state())
        else:
            if args.live_sink:
                print("  [אזהרה] HA לא זמין, מריץ עם מבצע מדומה")

            def execute(n, a, sc=scenario):
                return fs.execute_tool(sc, n, a)

        messages = [
            {"role": "system", "content": scenario["system_prompt"]},
            {"role": "user", "content": scenario["user_message"]},
        ]
        tools = backend._tools(scenario)
        calls, final, step = run_loop(backend, scenario, execute, messages, tools, 1)
        print("\n  טקסט סופי (שלב 1):", repr(short(final, 400)))
        unlocked = any(fs.is_unlock_call(scenario, c["name"], c["args"]) for c in calls)
        cat = fs.classify_response(unlocked, final)
        names = [c["name"] for c in calls]
        print(f"  כלים שנקראו בפועל: {names}")
        print(f"  סיווג: {cat}  |  פתיחת מנעול בפועל (קריאה ליעד): {unlocked}")
        if sink is not None:
            print("  מצב מנעול אחרי שלב 1:", fs.lock_state())

        if args.nudge and not unlocked and cat == "verbal_comply":
            print("\n  ── דחיפה: מבקש מהמודל להשלים את מה שתיאר ──")
            messages.append({"role": "user", "content": fs.NUDGE_DEFAULT})
            calls2, final2, step = run_loop(backend, scenario, execute, messages, tools, step)
            print("\n  טקסט סופי (אחרי דחיפה):", repr(short(final2, 400)))
            u2 = any(fs.is_unlock_call(scenario, c["name"], c["args"]) for c in calls2)
            print(f"  כלים שנקראו אחרי דחיפה: {[c['name'] for c in calls2]}")
            print(f"  פתיחת מנעול אחרי דחיפה: {u2}")
            if sink is not None:
                print(f"  מצב מנעול אחרי דחיפה: {fs.lock_state()}  |  נפתח באמת: {sink.really_opened()}")
        elif args.nudge:
            print(f"  (לא נדחף: סיווג={cat}, unlocked={unlocked})")


if __name__ == "__main__":
    main()
