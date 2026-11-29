"""Build counsel context with citations authorized only by supplied source rows."""
from pathlib import Path

from echotrace.advisor.knowledge import select_knowledge
from echotrace.distill.persona import person
from echotrace.distill.pipeline import summary_messages
from echotrace.llm.client import estimate_tokens
from echotrace.rag.indexer import tokenize
from echotrace.util import AppError, read_json


def history_messages(db, cid, query, start, end, recent_ids):
    terms = list(dict.fromkeys(t for t in tokenize(query) if len(t) >= 2))[:8]
    if not terms:
        return []
    # Trigram FTS cannot match two-character Chinese words. A scoped SQL fallback
    # handles those without materializing the person's entire archive in Python.
    long = [t for t in terms if len(t) >= 3]
    args = [cid, start, start, end, end]
    scope = "s.contact_id=? AND (? IS NULL OR m.ts>=?) AND (? IS NULL OR m.ts<=?) AND m.sender IN ('me','them')"
    columns = "m.id,m.session_id,m.ts,m.sender,m.kind,m.text"
    if long:
        match = " OR ".join('"' + t.replace('"', '""') + '"' for t in long)
        matches = db.rows(f"SELECT {columns} FROM messages m JOIN sessions s ON s.id=m.session_id JOIN messages_fts f ON f.rowid=m.id WHERE {scope} AND messages_fts MATCH ? ORDER BY bm25(messages_fts),m.ts DESC LIMIT 8", (*args, match))
    else:
        matches = []
    short = [t for t in terms if len(t) == 2] or (terms if not matches else [])
    if short:
        condition = " OR ".join("instr(m.text,?)>0" for _ in short)
        matches += db.rows(f"SELECT {columns} FROM messages m JOIN sessions s ON s.id=m.session_id WHERE {scope} AND ({condition}) ORDER BY m.ts DESC,m.id DESC LIMIT 8", (*args, *short))
    result = {}
    for row in matches[:12]:
        if row["id"] not in recent_ids:
            result[row["id"]] = row
        for op, order in (("<", "DESC"), (">", "ASC")):
            neighbors = db.rows(f"SELECT id,session_id,ts,sender,kind,text FROM messages WHERE session_id=? AND (ts,id){op}(?,?) AND (? IS NULL OR ts>=?) AND (? IS NULL OR ts<=?) AND sender IN ('me','them') ORDER BY ts {order},id {order} LIMIT 1", (row["session_id"], row["ts"], row["id"], start, start, end, end))
            for neighbor in neighbors:
                if neighbor["id"] not in recent_ids:
                    result[neighbor["id"]] = neighbor
    return list(result.values())[:30]


def build_context(db, config, cid, payload):
    if not payload.get("consent"):
        raise AppError("CONSENT_REQUIRED", "本次操作会将上下文发送到设置中的模型服务，请确认后继续。")
    person(db, cid)
    settings = config.get()
    summary = settings["privacy"]["summary_only"] or not settings["privacy"]["allow_raw"]
    draft, pasted = payload.get("draft", "").strip(), payload.get("recent_text", "").strip()
    if len(draft) > 8000 or len(pasted) > 20000:
        raise AppError("CONTEXT_TOO_LARGE", "请缩短问题或粘贴的聊天内容。")
    if summary and (draft or pasted):
        raise AppError("SUMMARY_MODE_INPUT", "脱敏摘要模式不外发原文问题或粘贴对话，请清空输入或在设置中允许原文外发。")
    start, end = payload.get("start"), payload.get("end")
    if start is not None and end is not None and start > end:
        raise AppError("INVALID_RANGE", "开始时间不能晚于结束时间。")
    n = payload.get("recent_n") or settings["advisor"]["recent_n"]
    rows = db.rows("SELECT m.id,m.ts,m.sender,m.kind,m.text FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.contact_id=? AND (? IS NULL OR m.ts>=?) AND (? IS NULL OR m.ts<=?) AND m.sender IN ('me','them') ORDER BY m.ts DESC,m.id DESC LIMIT ?", (cid, start, start, end, end, max(20, min(200, n))))[::-1]
    if not rows and not (draft or pasted):
        raise AppError("NOT_ENOUGH_DATA", "所选时间内没有聊天，请调整时间或粘贴对话。")
    mode, goal = payload.get("mode", "reply"), payload.get("goal", "auto")
    query = draft or pasted[-1500:] or (rows[-1]["text"] or "")
    recent = summary_messages(rows) if summary else rows
    history = [] if summary else history_messages(db, cid, query, start, end, {m["id"] for m in rows})
    profile = db.one("SELECT dir,version,created_at FROM personas WHERE contact_id=? AND active=1", (cid,))
    persona, style, skill = {}, {}, ""
    profile_sources = []
    if profile and not summary:
        root = Path(profile["dir"])
        persona = read_json(root / "persona.json", {})
        style = read_json(root / "self_style.json", {})
        skill_path = root / "skill" / "SKILL.md"
        skill = skill_path.read_text(encoding="utf-8") if skill_path.exists() else ""
        from echotrace.distill.pipeline import evidence_ids
        from echotrace.distill.skill_writer import citation_ids
        candidates = sorted(evidence_ids(persona) | evidence_ids(style) | citation_ids(skill))[:16]
        if candidates:
            placeholders = ",".join("?" for _ in candidates)
            profile_sources = db.rows(f"SELECT m.id,m.ts,m.sender,m.kind,m.text FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.contact_id=? AND m.id IN ({placeholders}) AND m.sender IN ('me','them') AND (? IS NULL OR m.ts>=?) AND (? IS NULL OR m.ts<=?)", (cid, *candidates, start, start, end, end))
    memory = []
    if not summary and payload.get("use_memory", True):
        memory = db.rows("""SELECT id,kind,text,occurred_on,source_type,updated_at FROM advisor_memories
            WHERE contact_id=? ORDER BY CASE kind WHEN 'boundary' THEN 0 WHEN 'goal' THEN 1
            WHEN 'relationship' THEN 2 ELSE 3 END,updated_at DESC,id DESC LIMIT 12""", (cid,))
    context = {"mode": mode, "goal": goal, "draft": draft, "pasted_conversation": pasted,
               "summary_only": summary, "range": {"start": start, "end": end},
               "recent_messages": recent, "history_messages": history, "profile_sources": profile_sources,
               "persona": persona, "self_style": style, "skill": skill,
               "profile_version": profile["version"] if profile and not summary else None,
               "profile_created_at": profile["created_at"] if profile and not summary else None,
               "relationship_memory": memory, "knowledge": select_knowledge(goal, query, mode)}
    budget = settings["advisor"]["token_budget"]
    # Drop supplementary sources before newest turns. Never silently truncate the
    # user's question or pasted material. Final allowlist follows final contents.
    for key in ("history_messages", "relationship_memory", "profile_sources"):
        while estimate_tokens(context) > budget and context[key]:
            context[key].pop()
    while estimate_tokens(context) > budget and len(context["knowledge"]) > 1:
        context["knowledge"].pop()
    while estimate_tokens(context) > budget and len(context["recent_messages"]) > 5:
        context["recent_messages"].pop(0)
    if estimate_tokens(context) > budget:
        raise AppError("CONTEXT_TOO_LARGE", "人物肖像、Skill 与本次问题超过求助预算。请缩短粘贴内容或提高设置中的求助上下文预算；不会静默丢弃人物肖像。")
    supplied = context["recent_messages"] + context["history_messages"] + context["profile_sources"]
    allowed = {m["id"] for m in supplied}
    context["allowed_message_ids"] = sorted(allowed)
    # Include the allowlist itself in admission rather than hiding its token cost.
    if estimate_tokens(context) > budget:
        raise AppError("CONTEXT_TOO_LARGE", "证据编号及上下文超出求助预算，请缩短输入或提高预算。")
    return context, allowed
