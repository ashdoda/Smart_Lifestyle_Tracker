"""Assistant chat for the practitioner's patient page.

What it does
  1. Builds a small, fixed set of numbers for ONE patient (last 30 days: trend per area, missed check-ins, flags).
     The numbers are computed here in code, never by the model.
  2. Gives those numbers to a local model (Ollama) and returns its wording. Every request is written to the audit database.
  3. A summary is made automatically when a patient page opens and reused until the data (or model) changes.

Patient isolation: the model only ever receives the data built for the patient_id of the request. It has no tools and no
database access, so it cannot look up anyone else. The route checks the patient exists in the main database first.
"""
import hashlib
import json
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import audit, config, db, scoring

router = APIRouter(tags=["assistant chat"])

NO_DATA_ANSWER = "There isn't data to determine that."

SYSTEM_PROMPT = f"""You are an assistant for a clinician who is reviewing ONE patient's lifestyle check-in data.
Rules:
- Use only the DATA block below. It is the only information you have.
- Report what the data shows. Do not diagnose, do not suggest causes, and do not recommend treatment or medication changes.
- If the DATA cannot answer a question, reply exactly: "{NO_DATA_ANSWER}"
- Scores run 0 to 100 (higher is better); the green zone starts at the value in scale_note.
- DATA is about the one patient named in "patient". If asked about anyone else, say you only have this patient's data.
- "questions" lists each question this patient was asked in the window: how many times it was asked, answered and skipped
  (and the average answer for numeric ones), sorted with the most answered first. Use it for questions about engagement.
- The trend labels and numbers in DATA were computed by the system. Quote them as given. Do not recalculate them.
- A trend is the label plus change_in_points_over_window (how many points the score moved across the window). "average_score_in_window" is the mean of all scored days. It is NOT a starting or ending score, so never write "from X to Y" using it.
- Do not use the word "engagement" in a summary. Only describe check-in counts and question counts as numbers.
- If an area says "not enough data", say that for the area. Do not guess a trend for it.
- Plain text, short sentences, no markdown."""

SUMMARY_REQUEST = ("Write a summary of this patient's last 30 days for the clinician (about 120 words): "
                   "first the overall trend label with its change_in_points_over_window and average_score_in_window; then each area that has a trend the same way; "
                   "then state, using the numbers in check_ins: how many morning and evening check-ins were missed entirely, "
                   "how many were completed with skipped questions, how many days had no check-in at all, and how many of the completed "
                   "check-ins were quick versus full. Report the data only.")


# ---------------------------------------------------------------- the data the model gets (one patient only)
def _trend(points: list[tuple[int, float]]) -> dict:
    """points = (day number, value). Straight-line trend across the window, in points on the 0-100 scale."""
    n = len(points)
    if n < config.CHAT_MIN_DAYS:
        return {"trend": "not enough data", "scored_days": n}
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    change = slope * (xs[-1] - xs[0])
    label = "improved" if change >= config.CHAT_TREND_POINTS else "declined" if change <= -config.CHAT_TREND_POINTS else "steady"
    return {"trend": label, "scored_days": n, "change_in_points_over_window": round(change, 1), "average_score_in_window": round(my, 1)}


def build_stats(con, pid: int) -> dict:
    """Everything the model may see about this patient. Only queries filtered by pid."""
    p = db.get_patient(con, pid)
    today = config.checkin_today(int(db.setting_float(con, "day_start_hour")))
    end = today - timedelta(days=1)                       # finished days only; today is still in progress
    start = max(today - timedelta(days=config.CHAT_WINDOW_DAYS), date.fromisoformat(p["enrolled_on"]))
    days = scoring.day_list(con, pid, start.isoformat(), end.isoformat(), today.isoformat()) if start <= end else []
    names = {r["domain"]: r["name"] for r in con.execute("SELECT domain, name FROM domains")}
    index = lambda d: (date.fromisoformat(d["date"]) - start).days

    overall = _trend([(index(d), d["score"]) for d in days if d["score"] is not None])
    per_domain: dict[str, list[tuple[int, float]]] = {}
    for d in days:
        for dom, v in d["domains"].items():
            per_domain.setdefault(dom, []).append((index(d), v["percent"]))
    domains = {names.get(dom, dom): _trend(pts) for dom, pts in sorted(per_domain.items())}

    # Full miss = a morning or evening slot with no completed check-in. Partial = completed, but at least one question was
    # skipped (a graded question left blank, or an optional one). Quick and full check-ins both count as completed.
    done: dict[str, set[str]] = {"morning": set(), "evening": set()}
    partial: dict[str, set[str]] = {"morning": set(), "evening": set()}
    quick = full = 0                                      # completed check-ins by length (both slots together)
    for r in con.execute(
            "SELECT c.checkin_day, c.slot, c.length, MAX(a.status IN ('skipped','optional_skip')) AS has_skip FROM checkins c "
            "LEFT JOIN answers a ON a.checkin_id = c.checkin_id WHERE c.patient_id = ? AND c.slot IN ('morning','evening') "
            "AND c.status = 'completed' AND c.checkin_day BETWEEN ? AND ? GROUP BY c.checkin_id",
            (pid, start.isoformat(), end.isoformat())):
        done[r["slot"]].add(r["checkin_day"])
        quick, full = quick + (r["length"] == "quick"), full + (r["length"] == "full")
        if r["has_skip"]:
            partial[r["slot"]].add(r["checkin_day"])
    n_days = len(days)
    check_ins = {"days_in_window": n_days,
                 "completed_quick": quick, "completed_full": full,
                 **{slot: {"missed_entirely": n_days - len(done[slot]), "completed_with_skipped_questions": len(partial[slot])}
                    for slot in ("morning", "evening")},
                 "days_without_any_check_in": n_days - len(done["morning"] | done["evening"])}

    # How the patient engaged with each question in the window (only this patient's answers).
    questions = []
    for r in con.execute(
            "SELECT q.question_id, q.domain, q.text, q.answer_type, COUNT(*) AS asked, "
            "SUM(a.status = 'answered') AS answered, SUM(a.status IN ('skipped','optional_skip')) AS skipped, "
            "AVG(CASE WHEN a.status = 'answered' THEN a.value_numeric END) AS avg "
            "FROM answers a JOIN checkins c ON c.checkin_id = a.checkin_id JOIN questions q ON q.question_id = a.question_id "
            "WHERE c.patient_id = ? AND c.status = 'completed' AND c.checkin_day BETWEEN ? AND ? "
            "GROUP BY q.question_id ORDER BY answered DESC, asked DESC, q.question_id LIMIT 40",
            (pid, start.isoformat(), end.isoformat())):
        item = {"id": r["question_id"], "area": names.get(r["domain"], r["domain"]), "text": r["text"][:90], "type": r["answer_type"],
                "asked": r["asked"], "answered": r["answered"] or 0, "skipped": r["skipped"] or 0}
        if r["avg"] is not None:
            item["average_answer"] = round(r["avg"], 1)
        questions.append(item)

    flag_rows = scoring.flags(con, pid, today.isoformat(), start.isoformat())[:8] if days else []
    return {
        "patient": {"id": pid, "name": p["preferred_name"] or p["first_name"]},
        "scale_note": f"Scores are 0-100, higher is better. The green zone starts at {db.setting_float(con, 'green_min'):g}.",
        "window": {"start": start.isoformat(), "end": end.isoformat(), "days": len(days)},
        "enough_data": overall["trend"] != "not enough data",
        "min_scored_days_needed": config.CHAT_MIN_DAYS,
        "overall": overall,
        "areas": domains,
        "check_ins": check_ins,
        "questions": questions,
        "days_in_green_zone": sum(1 for d in days if d["in_green_zone"]),
        "flags": [f["text"] for f in flag_rows],
        "daily": [{"date": d["date"], "score": d["score"], "check_ins": d["checkins_done"],
                   "areas": {names.get(k, k): v["percent"] for k, v in d["domains"].items()}} for d in days],
    }


def fingerprint(stats: dict) -> str:
    return hashlib.sha256(json.dumps(stats, sort_keys=True).encode()).hexdigest()[:32]


def not_enough_data_text(stats: dict) -> str:
    c = stats["check_ins"]
    return (f"Not enough data. Only {stats['overall']['scored_days']} scored days in the last 30 days; "
            f"at least {stats['min_scored_days_needed']} are needed to report a trend. "
            f"The patient missed {c['morning']['missed_entirely']} morning check-ins entirely and "
            f"{c['evening']['missed_entirely']} evening check-ins entirely, completed "
            f"{c['morning']['completed_with_skipped_questions']} morning and {c['evening']['completed_with_skipped_questions']} "
            f"evening check-ins with skipped questions, and had {c['days_without_any_check_in']} days without any check-in. "
            f"Of the completed check-ins, {c['completed_quick']} were quick and {c['completed_full']} were full.")


def _system_message(stats: dict) -> dict:
    return {"role": "system", "content": SYSTEM_PROMPT + "\n\nDATA (JSON):\n" + json.dumps(stats, separators=(",", ":"))}


def _clean_history(history) -> list[dict]:
    return [{"role": t.role, "content": t.content[:4000]} for t in history[-config.CHAT_HISTORY_TURNS:]]


# ---------------------------------------------------------------- the model (Ollama)
class ModelOffline(Exception):
    pass


class ModelError(Exception):
    pass


def resolve_model(name: str | None) -> tuple[str, dict]:
    name = name or config.CHAT_DEFAULT_MODEL
    cfg = config.CHAT_MODELS.get(name)
    if cfg is None:
        raise HTTPException(400, f"Unknown model '{name}'. Choose one of: {', '.join(config.CHAT_MODELS)}")
    return name, cfg


def model_settings(cfg: dict) -> dict:
    s = {"temperature": config.CHAT_TEMPERATURE, "num_predict": config.CHAT_MAX_TOKENS, "num_ctx": config.CHAT_NUM_CTX}
    if "think" in cfg:
        s["think"] = cfg["think"]
    return s


def call_model(cfg: dict, messages: list[dict], max_tokens: int | None = None) -> str:
    """One non-streaming chat call to Ollama. Raises ModelOffline / ModelError with a short message."""
    settings = model_settings(cfg)
    body = {"model": cfg["tag"], "messages": messages, "stream": False, "keep_alive": config.CHAT_KEEP_ALIVE,
            "options": {"temperature": settings["temperature"], "num_predict": max_tokens or settings["num_predict"],
                        "num_ctx": settings["num_ctx"]}}
    if "think" in settings:
        body["think"] = settings["think"]
    req = urllib.request.Request(config.OLLAMA_URL + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=config.CHAT_TIMEOUT_S) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read()).get("error", "")
        except Exception:
            pass
        raise ModelError(f"The model server returned an error ({e.code}). {detail}".strip())
    except TimeoutError:                                  # the server answered the connection but not the question in time
        raise ModelError("The model took too long to answer (it may still be loading). Try again in a moment.")
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise ModelError("The model took too long to answer (it may still be loading). Try again in a moment.")
        raise ModelOffline("Not connected: the local model server (Ollama) is not reachable.")
    except (ConnectionError, OSError):
        raise ModelOffline("Not connected: the local model server (Ollama) is not reachable.")
    return ((data.get("message") or {}).get("content") or "").strip()


def warm_up() -> None:
    """Load the default model into memory so the first real request is fast. Runs in the background; failures are ignored."""
    try:
        _, cfg = resolve_model(None)
        call_model(cfg, [{"role": "user", "content": "hi"}], max_tokens=1)
    except Exception:
        pass


def _ask_and_audit(kind: str, pid: int, provider: str, model_name: str, cfg: dict, messages: list[dict], stats: dict, fp: str | None):
    """Call the model, then ALWAYS write the audit row (success, error or timeout). Returns (reply, error, offline, audit_id)."""
    t0 = time.monotonic()
    reply = error = None
    offline = False
    try:
        reply = call_model(cfg, messages)
        if not reply:
            raise ModelError("The model returned an empty answer.")
    except ModelOffline as e:
        error, offline = str(e), True
    except ModelError as e:
        error = str(e)
    except Exception as e:                                # a bug must still leave an audit row
        error = f"Unexpected error: {type(e).__name__}"
    aid = audit.record(patient_id=pid, provider_id=provider, kind=kind, source="model", model_name=model_name, model_tag=cfg["tag"],
                       model_settings=json.dumps(model_settings(cfg)), prompt=json.dumps(messages), context_sent=json.dumps(stats),
                       response=reply if error is None else None, error=error, latency_ms=int((time.monotonic() - t0) * 1000),
                       fingerprint=fp)
    return reply, error, offline, aid


def _fail(error: str, offline: bool, aid: int | None):
    return JSONResponse(status_code=503 if offline else 502,
                        content={"reply": None, "error": error, "offline": offline, "audit_id": aid})


def _provider(request: Request) -> str:
    return request.headers.get("x-provider-id") or config.PROVIDER_ID_PLACEHOLDER


def _patient_stats(pid: int) -> dict:
    con = db.connect()
    try:
        if not db.get_patient(con, pid):
            raise HTTPException(404, f"Patient {pid} not found")
        return build_stats(con, pid)
    finally:
        con.close()


# ---------------------------------------------------------------- routes
class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    patient_id: int
    history: list[Turn] = []
    model: str | None = None


def installed_tags() -> set[str] | None:
    """Model tags Ollama has downloaded, or None if Ollama cannot be reached."""
    try:
        with urllib.request.urlopen(config.OLLAMA_URL + "/api/tags", timeout=3) as r:
            return {m.get("name", "") for m in json.loads(r.read()).get("models", [])}
    except Exception:
        return None


def is_installed(tag: str, have: set[str] | None) -> bool | None:
    return None if have is None else (tag in have or tag + ":latest" in have)


@router.get("/chat/models", summary="Models the chat can use, and whether each is installed in Ollama (for the model picker)")
def chat_models():
    have = installed_tags()                                # installed is null for every model when Ollama is not reachable
    return [{"name": n, "tag": c["tag"], "default": n == config.CHAT_DEFAULT_MODEL, "installed": is_installed(c["tag"], have)}
            for n, c in config.CHAT_MODELS.items()]


@router.get("/chat/status", summary="Is the local model server up and the default model installed?")
def chat_status():
    _, cfg = resolve_model(None)
    have = installed_tags()
    if have is None:
        return {"ok": False, "model": cfg["tag"], "detail": "Ollama is not reachable"}
    installed = is_installed(cfg["tag"], have)
    return {"ok": installed, "model": cfg["tag"], "detail": None if installed else f"Model not installed: ollama pull {cfg['tag']}"}


@router.get("/patients/{patient_id}/chat/summary", summary="30-day summary for one patient (made once per data version, then reused)")
def chat_summary(patient_id: int, request: Request, model: str | None = None, refresh: bool = Query(False)):
    provider = _provider(request)
    name, cfg = resolve_model(model)
    stats = _patient_stats(patient_id)
    fp = fingerprint(stats)

    if not stats["enough_data"]:                          # fixed wording, no model call, nothing to hallucinate
        text = not_enough_data_text(stats)
        hit = audit.find_summary(patient_id, fp, "rule")
        if hit:
            aid, cached = hit["audit_id"], True
        else:
            aid, cached = audit.record(patient_id=patient_id, provider_id=provider, kind="summary", source="rule", model_name="rule",
                                       model_tag=None, model_settings="{}", prompt="(no model call: not enough data)",
                                       context_sent=json.dumps(stats), response=text, error=None, latency_ms=0, fingerprint=fp), False
        audit.log_access(patient_id, provider, "view_summary", aid, cached)
        return {"reply": text, "error": None, "cached": cached, "model": "rule", "audit_id": aid, "enough_data": False}

    hit = None if refresh else audit.find_summary(patient_id, fp, name)
    if hit:
        audit.log_access(patient_id, provider, "view_summary", hit["audit_id"], True)
        return {"reply": hit["response"], "error": None, "cached": True, "model": name, "audit_id": hit["audit_id"], "enough_data": True}

    messages = [_system_message(stats), {"role": "user", "content": SUMMARY_REQUEST}]
    reply, error, offline, aid = _ask_and_audit("summary", patient_id, provider, name, cfg, messages, stats, fp)
    audit.log_access(patient_id, provider, "view_summary", aid, False)
    if error:
        return _fail(error, offline, aid)
    return {"reply": reply, "error": None, "cached": False, "model": name, "audit_id": aid, "enough_data": True}


@router.post("/chat", summary="Ask a question about one patient")
def chat(body: ChatIn, request: Request):
    provider = _provider(request)
    name, cfg = resolve_model(body.model)
    stats = _patient_stats(body.patient_id)               # 404 if the patient does not exist; only this patient's data
    messages = [_system_message(stats), *_clean_history(body.history), {"role": "user", "content": body.message}]
    reply, error, offline, aid = _ask_and_audit("question", body.patient_id, provider, name, cfg, messages, stats, None)
    audit.log_access(body.patient_id, provider, "ask_question", aid, False)
    if error:
        return _fail(error, offline, aid)
    return {"reply": reply, "error": None, "model": name, "audit_id": aid}
