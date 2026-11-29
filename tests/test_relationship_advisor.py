import json

import httpx
import pytest
from fastapi.testclient import TestClient

from echotrace.util import AppError, dumps


async def test_help_without_distillation(app, imported, model):
    cid, _ = imported
    result = await app.state.advisor.advise(cid, {"consent": True, "draft": "周末怎么约看展", "mode": "reply", "goal": "invite"})
    assert result["advice_id"]
    assert result["context_used"]["skill"] is False
    assert result["options"]
    assert len(model.calls) == 1
    assert model.calls[-1][1]["goal"] == "invite"
    assert 1 <= len(model.calls[-1][1]["knowledge"]) <= 3


async def test_pasted_only_no_invented_database_evidence(app, model):
    db = app.state.db
    cid = db.execute("INSERT INTO contacts(uid,display_name,slug,created_at) VALUES('paste','虚构','paste',1)")
    result = await app.state.advisor.advise(cid, {"consent": True, "draft": "怎么回复", "recent_text": "对方：今天好累", "mode": "reply"})
    assert all(not option["evidence"] for option in result["options"])
    assert result["context_used"]["messages"] == 0
    assert result["confidence_note"]


def test_context_range_and_foreign_ids(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    db = app.state.db
    rows = db.rows("SELECT id,ts FROM messages ORDER BY ts,id DESC")
    start = rows[len(rows)//2]["ts"]
    context, allowed = build_context(db, app.state.config, cid, {"consent": True, "draft": "周末", "start": start, "goal": "clarify", "mode": "analysis"})
    supplied = context["recent_messages"] + context["history_messages"]
    assert supplied and all(m["ts"] >= start for m in supplied)
    assert allowed == {m["id"] for m in supplied}
    assert context["mode"] == "analysis"


def test_memory_crud_is_scoped_and_not_model_fact(app, imported):
    cid, _ = imported
    other = app.state.db.execute("INSERT INTO contacts(uid,display_name,slug,created_at) VALUES('other','另一位','other',1)")
    with TestClient(app) as client:
        url = f"/api/contacts/{cid}/advisor/memories"
        created = client.post(url, json={"kind": "event", "text": "线下见面改到周日", "occurred_on": "2026-11-28"})
        assert created.status_code == 200, created.text
        item = created.json()["data"]
        assert item["source_type"] == "user_report"
        assert client.put(f"/api/contacts/{other}/advisor/memories/{item['id']}", json={"kind": "event", "text": "错误对象"}).status_code == 404
        assert client.put(url+f"/{item['id']}", json={"kind": "event", "text": "已改为下周"}).status_code == 200
        assert client.get(url).json()["data"][0]["text"] == "已改为下周"
        assert client.delete(url+f"/{item['id']}").status_code == 200
        assert client.get(url).json()["data"] == []


def test_summary_excludes_private_memory_and_paste(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    app.state.config.update({"privacy": {"summary_only": True}})
    with pytest.raises(AppError, match="原文"):
        build_context(app.state.db, app.state.config, cid, {"consent": True, "draft": "私密问题"})
    context, _ = build_context(app.state.db, app.state.config, cid, {"consent": True})
    assert context["relationship_memory"] == []
    assert context["history_messages"] == []
    assert "窗边的橘子" not in dumps(context)


def test_short_query_finds_raw_message_without_quotes(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    db = app.state.db
    first = db.one("SELECT id FROM messages ORDER BY ts,id LIMIT 1")["id"]
    db.execute("UPDATE messages SET text='周日取消，不再联系' WHERE id=?", (first,))
    context, allowed = build_context(db, app.state.config, cid, {"consent": True, "draft": "取消", "mode": "analysis"})
    assert first in allowed
    assert any(m["id"] == first for m in context["history_messages"])


def test_feedback_records_actual_action_only(app, imported):
    cid, _ = imported
    with TestClient(app) as client:
        url = f"/api/contacts/{cid}/advisor/memories"
        result = client.post(url, json={"kind": "feedback", "text": "还没有发送，准备改一下"})
        assert result.status_code == 200
        assert app.state.db.one("SELECT count(*) AS n FROM messages")["n"] == 600
        assert client.post(url, json={"kind": "hypothesis", "text": "她一定喜欢我"}).status_code == 422


@pytest.mark.parametrize("failure", ["foreign_message", "unknown_knowledge", "inference_as_fact"])
async def test_invalid_model_claims_are_not_saved(app, imported, model, monkeypatch, failure):
    from echotrace.llm import client as client_module
    async def no_wait(_):
        pass
    monkeypatch.setattr(client_module.asyncio, "sleep", no_wait)
    def invalid(request):
        response = model(request)
        body = response.json()
        output = json.loads(body["choices"][0]["message"]["content"])
        if failure == "foreign_message":
            output["options"][0]["evidence"] = [999999999]
        elif failure == "unknown_knowledge":
            output["knowledge_ids"] = ["not-provided"]
        else:
            output["facts"] = [{"value": "对方一定喜欢你", "source": "inference", "note": "没有原文", "evidence": []}]
        body["choices"][0]["message"]["content"] = dumps(output)
        return httpx.Response(200, json=body)
    app.state.llm.transport = httpx.MockTransport(invalid)
    with pytest.raises(AppError) as error:
        await app.state.advisor.advise(imported[0], {"consent": True, "draft": "帮我分析"})
    assert error.value.code == "LLM_OUTPUT_INVALID"
    assert not app.state.db.rows("SELECT * FROM local_actions WHERE action='advice'")


def test_budget_and_profile_allowlist(app, imported, tmp_path):
    from echotrace.advisor.context import build_context
    from echotrace.llm.client import estimate_tokens
    from echotrace.util import write_json
    cid, _ = imported
    db = app.state.db
    root = tmp_path / "profile"
    root.mkdir()
    mid = db.one("SELECT id FROM messages ORDER BY ts LIMIT 1")["id"]
    write_json(root / "persona.json", {"sections": [{"items": [{"value": "旧观察", "evidence": [mid, 99999999]}]}]})
    (root / "skill").mkdir()
    (root / "skill" / "SKILL.md").write_text("旧特征 evidence: 99999999", encoding="utf-8")
    db.execute("INSERT INTO personas(contact_id,version,dir,active,created_at) VALUES(?,1,?,1,1)", (cid, str(root)))
    app.state.config.update({"advisor": {"token_budget": 6000}})
    context, allowed = build_context(db, app.state.config, cid, {"consent": True, "draft": "怎么邀约", "goal": "invite"})
    assert estimate_tokens(context) <= 6000
    assert 99999999 not in allowed
    assert allowed == {m["id"] for key in ("recent_messages", "history_messages", "profile_sources") for m in context[key]}
    with pytest.raises(AppError, match="预算"):
        build_context(db, app.state.config, cid, {"consent": True, "recent_text": "字" * 15000})


def test_memory_recall_can_be_disabled_and_privacy_excludes_it(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    with TestClient(app) as client:
        client.post(f"/api/contacts/{cid}/advisor/memories", json={"kind": "boundary", "text": "私密边界不要周日联系"})
    context, _ = build_context(app.state.db, app.state.config, cid, {"consent": True})
    assert context["relationship_memory"][0]["text"] == "私密边界不要周日联系"
    context, _ = build_context(app.state.db, app.state.config, cid, {"consent": True, "use_memory": False})
    assert context["relationship_memory"] == []
    app.state.config.update({"privacy": {"summary_only": True}})
    context, _ = build_context(app.state.db, app.state.config, cid, {"consent": True})
    assert "私密边界" not in dumps(context)


def test_raw_retrieval_does_not_cross_contacts(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    db = app.state.db
    foreign = db.execute("INSERT INTO contacts(uid,display_name,slug,created_at) VALUES('f','foreign','f',1)")
    sid = db.execute("INSERT INTO sessions(contact_id) VALUES(?)", (foreign,))
    mid = db.execute("INSERT INTO messages(session_id,sender,ts,kind,text,raw,hash) VALUES(?,'them',1,'text','取消见面私密内容','{}','unique-foreign')", (sid,))
    context, allowed = build_context(db, app.state.config, cid, {"consent": True, "draft": "取消见面"})
    assert mid not in allowed
    assert "私密内容" not in dumps(context)


async def test_advice_history_and_feedback_link_isolation(app, imported):
    cid, _ = imported
    result = await app.state.advisor.advise(cid, {"consent": True, "draft": "回复"})
    other = app.state.db.execute("INSERT INTO contacts(uid,display_name,slug,created_at) VALUES('feedback','other','feedback',1)")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        rows = (await client.get(f"/api/contacts/{cid}/advisor/history")).json()["data"]
        assert rows[0]["payload"]["advice_id"] == result["advice_id"]
        assert (await client.get(f"/api/contacts/{other}/advisor/history")).json()["data"] == []
        assert (await client.post(f"/api/contacts/{other}/advisor/memories", json={"kind": "feedback", "text": "已发送", "advice_id": result["advice_id"]})).status_code == 400


def test_knowledge_bundle_is_pinned_and_routed():
    from echotrace.advisor.knowledge import library, select_knowledge
    manifest, docs = library()
    assert len(manifest["commit"]) == 40 and "MIT License" in docs["LICENSE"]
    assert "SKILL.md" in docs
    for goal, expected in (("invite", "invite"), ("repair", "conflict"), ("boundary", "reciprocity"), ("comfort", "comfort")):
        selected = select_knowledge(goal, "怎么回复", "reply")
        assert expected in {item["id"] for item in selected}
        assert 1 <= len(selected) <= 3
        assert all(len(item["content"]) <= 2200 for item in selected)


def test_range_validation_before_model(app, imported, model):
    with TestClient(app) as client:
        response = client.post(f"/api/contacts/{imported[0]}/advisor", json={"consent": True, "draft": "回复", "start": 100, "end": 1})
        assert response.json()["error"]["code"] == "INVALID_RANGE"
        assert client.post(f"/api/contacts/{imported[0]}/advisor", json={"consent": True, "goal": "invalid"}).status_code == 422
    assert not model.calls


def test_recent_events_do_not_evict_saved_boundaries(app, imported):
    from echotrace.advisor.context import build_context
    cid, _ = imported
    with TestClient(app) as client:
        url = f"/api/contacts/{cid}/advisor/memories"
        client.post(url, json={"kind": "boundary", "text": "我不希望工作时间被联系"})
        for i in range(14):
            client.post(url, json={"kind": "event", "text": f"普通近况 {i}"})
    context, _ = build_context(app.state.db, app.state.config, cid, {"consent": True})
    assert any(item["kind"] == "boundary" for item in context["relationship_memory"])
    assert len(context["relationship_memory"]) <= 12


async def test_existing_portrait_and_actual_advisor_skill_reach_model(app, imported, model, tmp_path):
    from echotrace.advisor.knowledge import library
    from echotrace.util import write_json
    cid, _ = imported
    root = tmp_path / "distilled-person"
    (root / "skill").mkdir(parents=True)
    mid = app.state.db.one("SELECT id FROM messages ORDER BY ts DESC LIMIT 1")["id"]
    portrait = {"sections": [{"key": "interaction", "items": [{"value": "虚构人物希望先确认时间再安排见面", "evidence": [mid], "inferred": True, "note": "仅供测试"}]}]}
    write_json(root / "persona.json", portrait)
    write_json(root / "self_style.json", {"sentence_length": {"value": "我的句子较短", "evidence": [mid]}})
    (root / "skill" / "SKILL.md").write_text(f"人物框架：先核对条件。 evidence: {mid}", encoding="utf-8")
    app.state.db.execute("INSERT INTO personas(contact_id,version,dir,active,created_at) VALUES(?,2,?,1,1)", (cid, str(root)))
    result = await app.state.advisor.advise(cid, {"consent": True, "draft": "怎么约对方见面", "goal": "invite"})
    _, context, request = model.calls[-1]
    assert context["persona"] == portrait
    assert context["skill"].startswith("人物框架")
    assert context["self_style"]["sentence_length"]["value"] == "我的句子较短"
    skill = library()[1]["SKILL.md"]
    assert any(message["role"] == "system" and skill in message["content"] for message in request["messages"])
    assert result["context_used"]["persona"] is True
    assert result["context_used"]["profile_version"] == 2
    assert result["advisor_skill"]["commit"] == library()[0]["commit"]
