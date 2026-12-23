import asyncio
import json

import pytest

from src import applicant as applicant_module
from src.applicant import APPLY_SELECTORS, CONFIRM_SELECTORS, Applicant
from src.cdp_client import CDPClient


class FakeCDP:
    """记录调用并模拟 CDP 行为的测试替身。"""

    def __init__(self, selector_ok: bool = False, text_clicked: bool = True):
        self.selector_ok = selector_ok
        self.text_clicked = text_clicked
        self.clicks: list[str] = []
        self.evals: list[str] = []
        self.navigated: list[tuple[str, str]] = []
        self.tabs_created = 0
        self.closed_tabs: list[str] = []

    async def click(self, target_id: str, selector: str) -> None:
        self.clicks.append(selector)
        if not self.selector_ok:
            raise RuntimeError(f"未找到元素: {selector}")

    async def eval(self, target_id: str, code: str):
        self.evals.append(code)
        return json.dumps({"clicked": self.text_clicked})

    async def navigate(self, target_id: str, url: str) -> None:
        self.navigated.append((target_id, url))

    async def new_tab(self, url: str) -> str:
        self.tabs_created += 1
        return f"tab-{self.tabs_created}"

    async def close_tab(self, target_id: str) -> None:
        self.closed_tabs.append(target_id)


def _no_sleep(monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(delay: float):
        sleeps.append(delay)

    monkeypatch.setattr(applicant_module.asyncio, "sleep", fake_sleep)
    return sleeps


def test_apply_selectors_are_valid_css():
    # 修复前使用的 :has-text() 是 Playwright 语法，浏览器 querySelector 会直接报错
    assert APPLY_SELECTORS
    for sel in APPLY_SELECTORS:
        assert ":has-text(" not in sel
        assert ":has(" not in sel


def test_apply_selector_click_success(monkeypatch):
    _no_sleep(monkeypatch)
    cdp = FakeCDP(selector_ok=True)

    ok = asyncio.run(Applicant(cdp).apply("tab", {"title": "Java 后端", "link": ""}))

    assert ok is True
    assert cdp.clicks[0] == APPLY_SELECTORS[0]
    assert cdp.evals == []  # 选择器命中后不再走文案兜底
    assert cdp.navigated == []


def test_apply_navigates_to_job_link(monkeypatch):
    sleeps = _no_sleep(monkeypatch)
    cdp = FakeCDP(selector_ok=True)

    ok = asyncio.run(
        Applicant(cdp).apply("tab", {"title": "Java 后端", "link": "https://example.com/job/1"})
    )

    assert ok is True
    assert cdp.navigated == [("tab", "https://example.com/job/1")]
    assert sleeps == [2, 1]


def test_apply_falls_back_to_text_click(monkeypatch):
    _no_sleep(monkeypatch)
    cdp = FakeCDP(selector_ok=False, text_clicked=True)

    ok = asyncio.run(Applicant(cdp).apply("tab", {"title": "Java 后端", "link": ""}))

    assert ok is True
    # 投递按钮与确认弹窗均先尝试 CSS 选择器，全部失败后再走文案点击
    assert cdp.clicks[: len(APPLY_SELECTORS)] == APPLY_SELECTORS
    assert len(cdp.clicks) == len(APPLY_SELECTORS) + len(CONFIRM_SELECTORS)
    # 至少 1 次投递按钮文案点击 + 1 次确认按钮文案点击
    assert len(cdp.evals) == 2


def test_apply_returns_false_when_button_not_found(monkeypatch):
    _no_sleep(monkeypatch)
    cdp = FakeCDP(selector_ok=False, text_clicked=False)

    ok = asyncio.run(Applicant(cdp).apply("tab", {"title": "Java 后端", "link": ""}))

    assert ok is False
    assert len(cdp.evals) == 1  # 未找到投递按钮后不再尝试确认弹窗


def test_cdp_client_click_rejects_js_exception():
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "result": {"result": {"type": "object", "subtype": "error"}},
                "exceptionDetails": {
                    "text": "Uncaught",
                    "exception": {"description": "SyntaxError: invalid selector"},
                },
            }

    class FakeHttp:
        async def post(self, *args, **kwargs):
            return Resp()

    client = CDPClient()
    client._client = FakeHttp()
    with pytest.raises(RuntimeError, match="SyntaxError"):
        asyncio.run(client.click("tab", "button:has-text('立即投递')"))


def test_cdp_client_click_accepts_success_response():
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"clicked": True, "tag": "BUTTON", "text": "立即投递"}

    class FakeHttp:
        async def post(self, *args, **kwargs):
            return Resp()

    client = CDPClient()
    client._client = FakeHttp()
    asyncio.run(client.click("tab", "button.apply-btn"))


def test_apply_one_creates_and_closes_own_tab(monkeypatch):
    _no_sleep(monkeypatch)
    cdp = FakeCDP(selector_ok=True)
    applicant = Applicant(cdp)

    ok = asyncio.run(applicant.apply_one({"title": "Python 开发", "link": ""}))

    assert ok is True
    assert cdp.tabs_created == 1
    assert cdp.closed_tabs == ["tab-1"]


def test_apply_jobs_returns_per_job_results(monkeypatch):
    _no_sleep(monkeypatch)
    cdp = FakeCDP()
    applicant = Applicant(cdp)

    async def fake_apply(tab, job):
        return job["title"] == "ok"

    monkeypatch.setattr(applicant, "apply", fake_apply)

    jobs = [{"title": "ok", "id": 1}, {"title": "no", "id": 2}]
    results = asyncio.run(applicant.apply_jobs(jobs, max_per_day=30))

    assert [r["success"] for r in results] == [True, False]
    assert [r["job"]["id"] for r in results] == [1, 2]
    assert cdp.closed_tabs == ["tab-1"]

    success, fail = asyncio.run(applicant.apply_batch(jobs, max_per_day=30))
    assert (success, fail) == (1, 1)
