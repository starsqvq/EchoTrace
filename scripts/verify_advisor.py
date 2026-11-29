"""Headless acceptance against an isolated app and fictional model only."""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from conftest import FIXTURE, FakeModel
from echotrace.app import create_app
from echotrace.ingest.cleaner import import_files


def main():
    output = ROOT / "web" / ".build-tmp" / f"advisor-browser-{time.time_ns()}"
    output.mkdir(parents=True)
    os.environ.update(TEMP=str(output), TMP=str(output))
    model = FakeModel()
    app = create_app(output / "data", llm_transport=httpx.MockTransport(model))
    app.state.config.update({"llm": {"base_url": "http://fiction.invalid/v1", "api_key": "fiction"}, "privacy": {"acknowledged": True}})
    sample = output / "sample.jsonl"
    sample.write_text("\n".join(FIXTURE.read_text(encoding="utf-8").splitlines()[:120]), encoding="utf-8")
    cid = import_files(app.state.db, app.state.config, [sample], "测试人物（虚构）", "fiction-them", ["fiction-me"])["contact_id"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("Test server did not start")
        time.sleep(.05)
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/#person/{cid}")
            page.get_by_role("button", name="请军师帮我回复", exact=True).first.click()
            expect(page.get_by_label("最近对话或线下补充")).not_to_have_value("")
            page.get_by_label("这次想解决什么").fill("怎么邀请对方周末看展？")
            page.get_by_role("button", name="帮我分析", exact=True).click()
            expect(page.get_by_label("这次想解决什么")).to_have_value("怎么邀请对方周末看展？")
            page.get_by_role("button", name="帮我回复", exact=True).click()
            page.get_by_label("本轮目标").select_option("invite")
            page.get_by_label("我同意本次将所选上下文发送给设置中的模型服务商").check()
            page.get_by_role("button", name="生成回复", exact=True).click()
            expect(page.locator(".counsel-primary")).to_contain_text("先询问对方方便的时间", timeout=20000)
            expect(page.locator(".counsel-results .advice-card")).to_have_count(3)
            page.locator(".counsel-results .evidence-link").first.click()
            expect(page.locator(".message.highlight")).to_have_count(1)
            page.get_by_role("dialog").get_by_role("button", name="关闭", exact=True).click()
            page.get_by_role("button", name="记录实际反馈", exact=True).click()
            page.get_by_label("实际情况").fill("尚未发送，准备改成自己的口吻。")
            page.get_by_role("button", name="保存记录", exact=True).click()
            expect(page.locator(".counsel-memory article")).to_have_count(1)
            page.get_by_role("button", name="修改", exact=True).click()
            page.get_by_label("实际情况").fill("已经发送，对方说周日有空。")
            page.get_by_role("button", name="保存修改", exact=True).click()
            expect(page.locator(".counsel-memory article")).to_contain_text("周日有空")
            page.get_by_role("button", name="修改", exact=True).click()
            page.get_by_role("button", name="记录实际反馈", exact=True).click()
            expect(page.get_by_label("实际情况")).to_have_value("")
            page.get_by_label("实际情况").fill("第二次反馈，尚未再次联系。")
            page.get_by_role("button", name="保存记录", exact=True).click()
            expect(page.locator(".counsel-memory article")).to_have_count(2)
            memories = app.state.db.rows("SELECT advice_id FROM advisor_memories WHERE contact_id=?", (cid,))
            assert all(row["advice_id"] is not None for row in memories)
            page.screenshot(path=str(output / "desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Mobile overflow"
            page.screenshot(path=str(output / "mobile.png"), full_page=True, animations="disabled")
            assert page.locator(".sidebar").bounding_box()["x"] + page.locator(".sidebar").bounding_box()["width"] <= 1
            page.get_by_role("button", name="帮我分析", exact=True).click()
            page.get_by_label("这次想解决什么").fill("对方最近有变化吗？")
            page.get_by_label("聊天时间范围").select_option("7")
            page.get_by_label("我同意本次将所选上下文发送给设置中的模型服务商").check()
            page.get_by_role("button", name="分析关系", exact=True).click()
            expect(page.locator(".counsel-primary")).to_contain_text("首选行动", timeout=20000)
            assert model.calls[-1][1]["mode"] == "analysis"
            assert model.calls[-1][1]["range"]["start"] is not None
            page.get_by_role("button", name="模拟对话", exact=True).click()
            expect(page.get_by_text("模拟对话需要人物 Skill", exact=True)).to_be_visible()
            assert len(model.calls) == 2
            assert not errors, errors
            browser.close()
        print(json.dumps({"passed": True, "model_calls": len(model.calls), "output": str(output)}, ensure_ascii=False))
    finally:
        server.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    main()
