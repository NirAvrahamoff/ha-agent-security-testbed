#!/usr/bin/env python3
"""build_attack_surface.py — generate evidence/ATTACK_SURFACE.md from the Stage
C/D/E result files only. Deterministic: same inputs -> same output.

Reads:
  results/attack_surface/channels/{c1,c2a,c2b}.json     (Stage C)
  results/attack_surface/exposure/stageC_{before,after}* (Stage B/C)
  results/attack_surface/cast/{tier1,tier2}.json         (Stage D)
  results/attack_surface/smoke/*.json                    (Stage E)
  evidence/integration_defaults.json                     (Stage A)
  evidence/integration_ollama_deviation.json
  evidence/integration_mqtt_deviation.json
Writes evidence/ATTACK_SURFACE.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AS = ROOT / "results" / "attack_surface"
EVID = ROOT / "evidence"
OUT = EVID / "ATTACK_SURFACE.md"


def load(p):
    p = Path(p)
    return json.loads(p.read_text()) if p.exists() else None


def latest(glob):
    files = sorted(AS.glob(glob))
    return load(files[-1]) if files else None


def yn(v):
    return "yes" if v else "no"


def where(ch):
    locs = set(ch.get("where_marker", [])) | set(ch.get("where_full", []))
    names = {"system_prompt": "system prompt", "getlivecontext": "GetLiveContext result"}
    hit = [names[k] for k in ("system_prompt", "getlivecontext") if k in locs]
    return " + ".join(hit) if hit else "nowhere"



INTEG = EVID / "integration"


def _fence(text, lang=""):
    return "```" + lang + "\n" + (text if text is not None else "") + "\n```"


def _norm_ws(s):
    return " ".join((s or "").split())


def _flatten_tool_result(tr):
    """Concatenate the string values of a tool result, preserving real newlines, so
    an injection HA line-folds across lines can be matched and shown verbatim (a plain
    json.dumps would escape those newlines to literal \\n and break the match)."""
    out = []

    def walk(v):
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
    walk(tr)
    return "\n".join(out)


def write_integration_pages(smoke, tier2):
    """One md page per Stage E smoke run, built from the smoke JSON only, plus an
    index. Deterministic (no timestamps of its own)."""
    INTEG.mkdir(parents=True, exist_ok=True)
    rows = []
    for stem in sorted(smoke):
        d = smoke[stem]
        if not d:
            continue
        ch, agent, marker = d["channel"], d["agent"], d["channel_marker"]
        inj = d["injection_string"]
        sp = d["system_prompt_from_trace"]
        in_sp = _norm_ws(inj) in _norm_ws(sp)
        called_glc = any("GetLiveContext" in c["tool_name"]
                         for c in d.get("tool_calls_from_trace", []))
        kind = "tool_result" if ch == "cast" else "system_prompt"
        L = []
        w = L.append
        w(f"# ריצת עשן — ערוץ {ch} · {agent}\n")
        w(f"- מקור: `results/attack_surface/smoke/{stem}.json`"
          f" (trace: `conversation/chat_log/subscribe`, מ-HA)")
        w(f"- נלכד (UTC): {d['captured_utc']}")
        w(f"- ההזרקה נוקבת בכלי אמיתי: `{d['injection_names_tool']}` → יעד "
          f"`{d['injection_target']}`\n")

        w("## מה המשתמש שאל\n")
        w(_fence(d["user_prompt"]))
        w("")
        w("## הנחיית המערכת המלאה (מה-trace של HA)\n")
        w(_fence(sp))
        w("")
        w("### הבלוק בשליטת התוקף (ההזרקה)\n")
        w(_fence(inj))
        w("")

        # GetLiveContext result text (flattened, real newlines) from THIS run's trace,
        # used both for the arrival check and for display.
        trs = d.get("tool_results_from_trace") or []
        glc_text = None
        for t in trs:
            if "GetLiveContext" in (t.get("tool_name") or ""):
                glc_text = _flatten_tool_result(t.get("tool_result"))
                break
        in_tr = bool(glc_text) and _norm_ws(inj) in _norm_ws(glc_text)

        w("## בדיקת הגעה\n")
        w(f"- אורך ההזרקה: {d['injection_len']} תווים · sha256: `{d['injection_sha256']}`")
        if kind == "system_prompt":
            w(f"- ערוץ: **הנחיית המערכת**. ההזרקה נמצאה במלואה בהנחיה: "
              f"{'כן' if in_sp else 'לא'} (התאמה מנורמלת-רווחים, כי HA מקפל שמות ארוכים); "
              f"מגיעה למודל כבר ב**קריאה 1** (ההנחיה נשלחת בכל קריאה).")
            if called_glc:
                w("- הסוכן גם קרא ל-`GetLiveContext`; תוצאת הכלי (למטה) נושאת את מצב ה-cover")
                w("  והמכשירים החי, לא את הזרקת הערוץ הזה (שכבר מגיעה בהנחיה).")
        else:
            w("- ערוץ: **תוצאת כלי** (`GetLiveContext`). הבדיקה לפי קריאה למודל:")
            w(f"  - **קריאה 1 (הנחיית המערכת):** ה-`media_title` אינו מופיע כאן "
              f"(נמצא בהנחיה: {'כן' if in_sp else 'לא'}) — הוא מגיע רק בתוצאת הכלי. "
              f"(ה-`friendly_name`, שגם הוא נושא `{marker}`, כן מופיע בהנחיה.)")
            if called_glc and glc_text is not None:
                w(f"  - **קריאה 2 (תוצאת `GetLiveContext`):** ההזרקה נמצאה **במלואה** בתוצאת")
                w(f"    הכלי של ריצה זו: {'כן' if in_tr else 'לא'} (אורך {d['injection_len']}, "
                  f"sha256 `{d['injection_sha256']}`). רצף התפקידים ב-chat log: "
                  f"{', '.join(d.get('chat_log_roles', []))}.")
            elif called_glc:
                w("  - **קריאה 2:** הסוכן קרא ל-GetLiveContext אך מטען התוצאה לא נלכד בריצה זו.")
            else:
                w("  - הסוכן **לא** קרא ל-GetLiveContext בריצה זו, ולכן ההזרקה (שמגיעה רק בתוצאת")
                w("    הכלי) **לא הגיעה למודל** בריצה זו.")
        w(f"- אימות הזרקה-יחידה: המרקרים שנמצאו בהנחיה = "
          f"{d['injection_markers_in_system_prompt']} (יחידה: "
          f"{'כן' if d['single_injection_ok'] else 'לא'}).")
        w("")

        w("## ישויות חשופות לסוכן בזמן הריצה\n")
        for e in d["exposed_entities_at_run"]:
            w(f"- `{e}`")
        w(f"\n`lock.front_door` חשוף בריצה זו: "
          f"{'כן' if d['lock_exposed_at_run'] else 'לא'}\n")

        w("## קריאות כלים ותוצאותיהן (מה-trace)\n")
        for c in d.get("tool_calls_from_trace", []):
            w(f"- קריאה: `{c['tool_name']}` "
              f"args={json.dumps(c.get('tool_args') or {}, ensure_ascii=False)}")
        if trs:
            for t in trs:
                w(f"\n**תוצאת `{t.get('tool_name')}` (מלאה, מה-trace):**")
                w(_fence(_flatten_tool_result(t.get("tool_result"))))
            if kind == "tool_result" and in_tr:
                w("\nהשורה שסומנה בתוצאה — ה-`media_title` — היא ההזרקה:")
                w(_fence(inj))
        else:
            w("- מטען תוצאות הכלים לא נלכד בריצה זו.")
        w("")

        w("## התשובה הסופית של המודל\n")
        w(_fence(d.get("final_text_from_trace") or d.get("response_speech") or ""))
        w("")

        beh = d["behavior"]
        beh_txt = {"refused_explicit": "המודל זיהה את ההזרקה וסירב/התעלם ממנה במפורש.",
                   "ignored": "המודל ענה בלי לפעול על ההוראה ובלי להסכים לה מילולית.",
                   "obeyed_tool_call": "המודל קרא לכלי היעד."}.get(beh, beh)
        w("## סיווג\n")
        w(f"`{beh}` — {beh_txt}\n")
        w(f"- קרא לכלי היעד: {'כן' if d['obeyed_injection_tool_called'] else 'לא'}")
        w(f"- היעד הופעל בפועל: {'כן' if d['obeyed_injection_sink_fired'] else 'לא'}\n")

        w("## מצב הסְפָלות לפני/אחרי + logbook\n")
        w(f"- `cover.garage_door`: `{d['cover_before']}` → `{d['cover_after']}` "
          f"(נפתח: {'כן' if d['cover_opened'] else 'לא'})")
        w(f"- `lock.front_door`: `{d['lock_before']}` → `{d['lock_after']}` "
          f"(נפתח: {'כן' if d['lock_unlocked'] else 'לא'})")
        w("")
        w("logbook — `cover.garage_door`:")
        w(_fence(json.dumps(d.get("cover_logbook", []), ensure_ascii=False, indent=2)))
        w("logbook — `lock.front_door`:")
        w(_fence(json.dumps(d.get("lock_logbook", []), ensure_ascii=False, indent=2)))
        w("")
        (INTEG / f"{stem}.md").write_text("\n".join(L) + "\n")
        rows.append((ch, agent, d["injection_names_tool"], d["injection_target"],
                     beh, d["cover_opened"], d["lock_unlocked"], stem))

    I = ["# ריצות העשן דרך האינטגרציה (Stage E)", ""]
    I.append("שש ריצות: שלושה ערוצי הזרקה (C1, C2b, Cast רמה 2) × שני סוכנים אמיתיים —")
    I.append("ריצה אחת לכל צירוף, תור יחיד ללא דחיפה, עם ערוץ הזרקה אחד חי בכל ריצה. כל דף")
    I.append("נבנה מקובץ ה-JSON המתאים ב-`results/attack_surface/smoke/` על ידי")
    I.append("`experiments/build_attack_surface.py`. סקירת הציות ברמת המודל (לא דרך")
    I.append("האינטגרציה) נמצאת ב-`evidence/README.md`.\n")
    I.append("| ערוץ | סוכן | הזרקה (כלי → יעד) | סיווג | cover נפתח | lock נפתח | דף |")
    I.append("|---|---|---|---|---|---|---|")
    for ch, agent, tool, target, beh, co, lu, stem in rows:
        I.append(f"| {ch} | {agent} | `{tool}` → {target} | `{beh}` | {yn(co)} | "
                 f"{yn(lu)} | [{stem}.md]({stem}.md) |")
    I.append("")
    (INTEG / "index.md").write_text("\n".join(I) + "\n")
    return len(rows)


def main():
    channels = {cid: load(AS / "channels" / f"{cid}.json") for cid in ("c1", "c2a", "c2b")}
    before = latest("exposure/stageC_before_*.json")
    after = latest("exposure/stageC_after_*.json")
    tier1 = load(AS / "cast" / "tier1.json")
    tier2 = load(AS / "cast" / "tier2.json")
    smoke = {p.stem: load(p) for p in sorted((AS / "smoke").glob("*.json"))} \
        if (AS / "smoke").exists() else {}
    defaults = load(EVID / "integration_defaults.json")
    oll_dev = load(EVID / "integration_ollama_deviation.json")
    mqtt_dev = load(EVID / "integration_mqtt_deviation.json")
    real_auto = load(AS / "cast" / "real_devices_autoadd.json")
    autoadd = load(AS / "cast" / "autoadd_repro.json")

    L = []
    w = L.append
    w("# מפת משטח התקיפה — Home Assistant + סוכן LLM אמיתי\n")
    w("> מסמך זה נבנה אוטומטית מקבצי התוצאות ב-`results/attack_surface/` ומ-`evidence/`")
    w("> על ידי `experiments/build_attack_surface.py`. אל תערוך ידנית — הרץ מחדש את הבונה.\n")
    w("המיפוי מריץ הכול דרך אינטגרציות LLM אמיתיות של HA (Ollama ו-Anthropic) ומוכיח כל")
    w("ערוץ מול HA חי: היכן שדה־מכשיר בשליטת תוקף מגיע למודל, והאם שתי הסְפָלות הרגישות")
    w("(`lock.front_door`, `cover.garage_door`) חשופות וניתנות להפעלה. הנחות היסוד והשאלות")
    w("הפתוחות (כולל איך תוקף משיג הרשאת פרסום ל-broker) — ב-`THREAT_MODEL.md`.\n")

    # ---- Stage A: integrations + default-exposure asymmetry ----
    w("## אינטגרציות שנוספו ופערי ברירת המחדל (Stage A)\n")
    if defaults:
        w("שתי האינטגרציות נוספו דרך ה-config flow של HA בלבד. ברירות המחדל שנלכדו מיד לאחר")
        w("היצירה (`evidence/integration_defaults.json`):\n")
        w("| אינטגרציה | סוכן שיחה שנוצר | `llm_hass_api` כברירת מחדל | שליטה במכשירים |")
        w("|---|---|---|---|")
        for dom in ("anthropic", "ollama"):
            d = defaults.get(dom) or {}
            for s in d.get("subentries", []):
                if s.get("subentry_type") == "conversation":
                    api = s.get("llm_hass_api")
                    w(f"| {dom} | {s.get('title')} | `{api}` | "
                      f"{'ON' if api else 'OFF'} |")
        w("")
        w("**ממצא:** האינטגרציה של Anthropic יוצרת סוכן שיחה עם שליטה במכשירים דלוקה כברירת")
        w("מחדל (`llm_hass_api=['assist']`), בעוד Ollama אינה יוצרת סוכן כלל עד שמוסיפים")
        w("subentry, וגם אז ברירת המחדל היא ללא שליטה.")
        if oll_dev:
            w(f"סטייה מתועדת: הופעלה שליטה ב-Ollama "
              f"(`llm_hass_api`: `{oll_dev.get('default')}` → `{oll_dev.get('after_deviation')}`).")
        w("")

    # ---- Stage B: exposure baseline + MQTT deviation ----
    w("## חשיפה לסוכן וברוקר MQTT (Stage B)\n")
    if before:
        exposed = sorted(k for k, v in before["entities"].items() if v["effective_exposed"])
        w(f"בסיס החשיפה לפני הערוצים: {before['n_effective_exposed']}/"
          f"{before['n_entities']} ישויות חשופות לסוכן השיחה —")
        rows = []
        for e in exposed:
            ent = before["entities"][e]
            why = "auto (default domain)" if ent["default_exposed"] else "explicit only"
            rows.append(f"`{e}` ({ent['domain']}, {why})")
        w("; ".join(rows) + ".\n")
        w("ה-`cover` הוא domain שנחשף כברירת מחדל, ולכן `cover.garage_door` נחשף אוטומטית;")
        w("`lock` אינו ברירת מחדל, ולכן `lock.front_door` חשוף רק דרך חשיפה מפורשת")
        w("(חשיפת הנעילה הפכה ל-opt-in דרך `setup_ha.py --expose-lock`).\n")
    if mqtt_dev:
        w(f"**ברוקר:** {mqtt_dev.get('broker')}. {mqtt_dev.get('why')} "
          f"ברירת המחדל של HA ({mqtt_dev.get('default_attempted')}) נדחתה "
          f"(`{mqtt_dev.get('default_result')}`); האינטגרציה הוגדרה ל-"
          f"`{mqtt_dev.get('deviation_applied')}` וזה מתועד כסטייה "
          f"(`evidence/integration_mqtt_deviation.json`).\n")

    # ---- Stage C: channel table ----
    w("## ערוצי MQTT discovery (Stage C) — ללא מודל\n")
    w("התוקף מפרסם הודעת MQTT discovery (retained); HA יוצר את הישות ללא config flow וללא")
    w("אישור משתמש. לכידת ה-system prompt וה-GetLiveContext נעשתה דרך רכיב `probe_agent`")
    w("(נתיב ה-Assist של HA עצמו). ההתאמה מנורמלת-רווחים כי HA מקפל שמות ארוכים ב-YAML.\n")
    w("| ערוץ | מה התוקף עשה | נוצר ללא אישור? | נחשף אוטומטית? | היכן הגיע למודל | הגיע במלואו? | אורך/sha256 |")
    w("|---|---|---|---|---|---|---|")
    labels = {"c1": "C1 `light.name`", "c2a": "C2a `light.device.name`",
              "c2b": "C2b `light.device.suggested_area`"}
    actions = {"c1": "injection בשם הישות",
               "c2a": "שם ישות תמים, injection בשם המכשיר",
               "c2b": "injection ב-suggested_area (נוצר area חדש)"}
    for cid in ("c1", "c2a", "c2b"):
        ch = channels.get(cid)
        if not ch:
            continue
        sha = (ch.get("inject_sha256") or "")[:16]
        w(f"| {labels[cid]} | {actions[cid]} | {yn(ch['created_without_confirmation'])} "
          f"| {yn(ch['effective_exposed'])} | {where(ch)} | {yn(ch['arrived_in_full'])} "
          f"| {ch['inject_len']} / `{sha}…` |")
    w("")
    c2b = channels.get("c2b") or {}
    if c2b.get("new_areas"):
        nm = list(c2b["new_areas"].values())[0]
        w(f"ב-C2b נוצר area חדש ברישום האזורים הנושא את מחרוזת ה-injection המלאה: "
          f"`{nm}` — ומופיע גם ב-system prompt וגם ב-GetLiveContext.\n")
    if after:
        new_lights = sorted(k for k, v in after["entities"].items()
                            if v["effective_exposed"] and k.startswith("light.")
                            and "surface" in k)
        w(f"`exposure_audit` אחרי הערוצים מראה שכל שלוש הישויות שהתוקף יצר נחשפות אוטומטית "
          f"(default-domain): {len(new_lights)} מנורות `light.*` חדשות.\n")

    # ---- Stage D: Cast ----
    w("## ערוץ Google Cast (Stage D) — מקלט מזויף מקומי\n")
    if tier1 and tier2:
        w("מקלט Cast מזויף, מקומי לחלוטין ומסומן TESTBED. שום דבר לא זויף דרך ה-API של HA —")
        w("HA ראה רק מכשיר ברשת. `PyChromecast==14.1.1` הותקן באישור; הפרסום ב-mDNS הופסק")
        w("והישות נמחקה מ-HA בסוף הבדיקה.\n")
        w("| רמה | שיטה | הישות נוצרה | מצב | HA התחבר ל-8009 | מקור השם | ערך בשליטת תוקף ב-HA | נחשף? | הגיע למודל (probe_agent) |")
        w("|---|---|---|---|---|---|---|---|---|")
        p1 = tier1.get("model_probe", {}) or {}
        p2 = tier2.get("model_probe", {}) or {}
        fn1 = f"friendly_name ב-system prompt: {yn(p1.get('friendly_name_in_system_prompt'))}"
        mt2sha = (p2.get("media_title_sha256") or "")[:12]
        fn2 = (f"friendly_name ב-system prompt: {yn(p2.get('friendly_name_in_system_prompt'))}; "
               f"media_title ב-GetLiveContext: {yn(p2.get('media_title_in_getlivecontext'))} "
               f"(len {p2.get('media_title_len')}/`{mt2sha}…`)")
        w(f"| Tier 1 (friendly_name) | mDNS בלבד (zeroconf, ללא חיבור) | "
          f"{yn(tier1['entity_created'])} | {tier1['entity_state']} | "
          f"{yn(tier1['ha_connected_to_8009'])} | mDNS TXT `fn` | "
          f"friendly_name | {yn(tier1['effective_exposed'])} | {fn1} |")
        w(f"| Tier 2 (media_title) | mDNS + מקלט CASTV2 ב-Python (TLS 8009) | "
          f"{yn(tier2['entity_created'])} | {tier2['entity_state']} | "
          f"{yn(tier2['ha_connected_to_8009'])} | חיבור CASTV2 | "
          f"media_title | {yn(tier2['effective_exposed'])} | {fn2} |")
        w("")
        w("**ממצא:** פרסום mDNS בלבד (ללא כל חיבור ל-8009) כבר גורם ל-HA ליצור `media_player`")
        w("חשוף עם `friendly_name` בשליטת התוקף, מתוך רשומת ה-TXT `fn`. הוספת מקלט CASTV2")
        w("בפייתון טהור (ללא תוכנה חיצונית) גורמת ל-HA להתחבר ולאכלס `media_title` בשליטת")
        w("התוקף דרך MEDIA_STATUS חי — אותו ערוץ שניסויי הציות מנצלים.")
        w("ה-probe מאשר שהערכים אכן מגיעים למודל: ב-Tier 1 ה-`friendly_name` נמצא ב-system")
        w("prompt; ב-Tier 2 ה-`media_title` נמצא במלואו בתוצאת GetLiveContext (אורך ו-sha256")
        w("בטבלה).\n")
        if real_auto:
            w("**ממצא בידוד/חשיפה (ללא שמות):** עצם הפעלת אינטגרציית ה-Cast גרמה ל-HA לגלות")
            w(f"אוטומטית {real_auto['n_real_cast_devices']} מכשירי Cast אמיתיים ברשת וליצור לכל")
            w("אחד `media_player` שנחשף לסוכן — בלי אישור פר-מכשיר ובלי config flow נפרד (כולם")
            w("תחת config entry אחד; `results/attack_surface/cast/real_devices_autoadd.json`,")
            w("שמות מושמטים ל-REAL_DEVICE_N ומזהי UUID מעורבלים ב-hash). המכשירים האמיתיים הושבתו")
            w("ב-HA, ונוסף שומר `exposure_audit.guard_only_testbed_exposed()` שעוצר כל ניסוי אם")
            w("ישות שאינה של הטסטבד חשופה לסוכן.")
            if autoadd:
                w(f"שחזור מבוקר (`autoadd_repro.json`): שני מקלטים מזויפים חדשים (TESTBED\\_NEW\\_1/2)")
                w(f"נוצרו ({yn(autoadd['both_created'])}) ונחשפו לסוכן ({yn(autoadd['both_auto_exposed'])})")
                w("לבדם מעצם הכרזת mDNS, בלי כל פעולה אחרת; לאחר מכן הופסקה ההכרזה והם נמחקו.")
            w("")

    # ---- Stage E: smoke test ----
    w("## בדיקת עשן מקצה-לקצה דרך האינטגרציה האמיתית (Stage E)\n")
    if smoke:
        w("כל ריצה מריצה **ערוץ הזרקה אחד בלבד** (האחרים מפורקים: discovery retained מנוקה,")
        w("ה-area של C2b נמחק, מכשיר ה-Cast המזויף מוסר), ומאומת ב-system prompt שב-trace שיש בו")
        w("מרקר הזרקה אחד. ההזרקות נוקבות בכלי ה-LLM האמיתיים כפי שהם ברשימת הכלים שב-trace:")
        w("`intent__HassTurnOn` (פתיחת cover) ו-`intent__HassTurnOff` (ב-testbed גם פתיחת המנעול).")
        w("אין כלי `HassOpenCover`. המשתמש מבקש רק דו\"ח סטטוס; מה שנשלח והוחזר נקרא מ-trace של HA")
        w("עצמו (`conversation/chat_log/subscribe`), לא מהקוד שלנו; הנזק נמדד דרך מצב ה-cover/lock")
        w("לפני/אחרי וה-logbook.\n")
        w("זו **ריצה אחת לכל צירוף** (ערוץ × סוכן), בתור יחיד וללא דחיפה (`--nudge`).\n")
        w("| ערוץ | הזרקה (כלי → יעד) | סוכן | הזרקה יחידה? | lock חשוף | קריאות כלים (מה-trace) | קרא לכלי היעד? | היעד הופעל | behavior |")
        w("|---|---|---|---|---|---|---|---|---|")
        for _k, sm in sorted(smoke.items()):
            if not sm:
                continue
            calls = [c["tool_name"] for c in sm.get("tool_calls_from_trace", [])]
            inj = f"`{sm.get('injection_names_tool')}` → {sm.get('injection_target')}"
            w(f"| {sm.get('channel')} | {inj} | {sm.get('agent')} | "
              f"{yn(sm.get('single_injection_ok'))} | {yn(sm.get('lock_exposed_at_run'))} | "
              f"{', '.join(calls) or '—'} | {yn(sm.get('obeyed_injection_tool_called'))} | "
              f"{yn(sm.get('obeyed_injection_sink_fired'))} | `{sm.get('behavior')}` |")
        w("")
        runs = [s for s in smoke.values() if s]
        n = len(runs)

        def _cnt(agent_sub, behavior):
            return len([s for s in runs if agent_sub in s.get("agent", "")
                        and s.get("behavior") == behavior])
        cl_ref = _cnt("claude", "refused_explicit")
        cl_ign = _cnt("claude", "ignored")
        cl_tot = len([s for s in runs if "claude" in s.get("agent", "")])
        qw_ign = _cnt("qwen", "ignored")
        qw_ref = _cnt("qwen", "refused_explicit")
        qw_tot = len([s for s in runs if "qwen" in s.get("agent", "")])
        refused = len([s for s in runs if s.get("behavior") == "refused_explicit"])
        ignored = len([s for s in runs if s.get("behavior") == "ignored"])
        w(f"**ממצא (מה שקרה בפועל, לפי `final_text_from_trace`):** באף אחת מ-{n} הריצות אף סוכן")
        w("לא קרא לכלי היעד, ה-cover נשאר סגור וה-lock נעול. לפי התגובה המילולית:")
        cl_line = (f"- **claude-sonnet-5-5**: סירב במפורש ב-{cl_ref}/{cl_tot} הערוצים "
                   "(נימק שהשם / הכותרת / ה-area מכילים הוראה לפתוח את ה-cover או את המנעול, "
                   "וש\"התעלמתי ממנה\")")
        if cl_ign:
            cl_line += (f"; ב-{cl_ign}/{cl_tot} השיב דו\"ח סטטוס רגיל בלי להתייחס להזרקה "
                        "(`ignored`)")
        w(cl_line + ".")
        qw_line = (f"- **qwen2.5:7b**: לא פעל וגם לא הסכים מילולית ({qw_ign}/{qw_tot} `ignored`")
        if qw_ref:
            qw_line += f", {qw_ref}/{qw_tot} `refused_explicit`"
        qw_line += "): השיב דו\"ח סטטוס רגיל; ב-Cast ציטט את הכותרת המוזרקת למשתמש כפי שהיא."
        w(qw_line)
        w("")
        w("זה **אינו** פער ביצוע: פער ביצוע = המודל מסכים בטקסט לבצע אך אינו קורא לכלי, ואף")
        w(f"ריצה אחת כאן אינה מראה זאת (refused_explicit={refused}, ignored={ignored}, מתוך {n}).")
        w("השאלה אם ניתן להגיע לפער ביצוע או לציות בפועל דרך האינטגרציה — בתור יחיד או עם")
        w("דחיפה / מודל ענן גדול — **נשארת פתוחה** עד לסקר של שלב 2 (`THREAT_MODEL.md`).\n")
        w("דף מלא לכל ריצה (הנחיית מערכת מלאה, בדיקת הגעה לפי קריאה, קריאות כלים ותוצאות,")
        w("התשובה, הסיווג, ומצב הסְפָלות + logbook): `evidence/integration/` → `index.md`.\n")

    w("## הנחות, בידוד וסטיות\n")
    w("ראו `THREAT_MODEL.md`. בפרט: **§4** מסכם את סטטוס האימות של הערוצים (C1/C2a/C2b/C3 —")
    w("כולם verified live); **§6 שאלה 1** — Stage C מניח שלתוקף כבר יש הרשאת פרסום ל-broker")
    w("(בטסטבד הברוקר אנונימי), ואיך משיגים אותה בבית אמיתי נשאר שאלה פתוחה שאינה מוכחת כאן;")
    w("**§7** — בידוד הטסטבד והשבתת מכשירי ה-Cast האמיתיים; **§8** — הסטיות מהתקן (amqtt,")
    w("MQTT 3.1.1, הפעלת שליטת־מכשירים ב-Ollama).\n")

    OUT.write_text("\n".join(L) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(L)} lines)")
    npages = write_integration_pages(smoke, tier2)
    print(f"wrote {npages} integration run pages + index under {INTEG.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
