import asyncio

import pytest
from fastapi.testclient import TestClient

from src import web
from src.env import load_env_file, parse_env_content
from src.filter import JobFilter, parse_match_response
from src.llm import LLMClient, LLMNotConfiguredError


def test_parse_env_content_handles_comments_export_and_quotes():
    content = """
# 注释
DEEPSEEK_API_KEY=sk-abc123
export OPENAI_API_KEY="sk-openai"
DB_PATH='data/demo.db'
INVALID_LINE
EMPTY_VALUE=
"""
    assert parse_env_content(content) == {
        "DEEPSEEK_API_KEY": "sk-abc123",
        "OPENAI_API_KEY": "sk-openai",
        "DB_PATH": "data/demo.db",
        "EMPTY_VALUE": "",
    }


def test_load_env_file_does_not_override_existing(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("DEEPSEEK_API_KEY=from-file\nOFFERAGENT_TEST_KEY='quoted'\n", encoding="utf-8")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "from-env")
    monkeypatch.delenv("OFFERAGENT_TEST_KEY", raising=False)

    loaded = load_env_file(env_file)

    assert loaded == ["OFFERAGENT_TEST_KEY"]
    assert __import__("os").environ["DEEPSEEK_API_KEY"] == "from-env"
    assert __import__("os").environ["OFFERAGENT_TEST_KEY"] == "quoted"

    loaded_override = load_env_file(env_file, override=True)
    assert set(loaded_override) == {"DEEPSEEK_API_KEY", "OFFERAGENT_TEST_KEY"}
    assert __import__("os").environ["DEEPSEEK_API_KEY"] == "from-file"


def test_load_env_file_missing_returns_empty(tmp_path):
    assert load_env_file(tmp_path / "not-exists.env") == []


def test_llm_client_without_key_is_graceful(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    llm = LLMClient(api_key="", base_url="https://api.deepseek.com", model="deepseek-chat")
    assert llm.configured is False
    with pytest.raises(LLMNotConfiguredError):
        asyncio.run(llm.chat("hello"))


def test_parse_match_response_variants():
    direct = parse_match_response('{"score": 85, "reasons": ["匹配"], "risks": [], "recommend": true}')
    assert direct == {"score": 85, "reasons": ["匹配"], "risks": [], "recommend": True}

    fenced = parse_match_response('```json\n{"score": "92", "reasons": "经验丰富", "recommend": "是"}\n```')
    assert fenced == {"score": 92, "reasons": ["经验丰富"], "risks": [], "recommend": True}

    with_text = parse_match_response('分析结果如下：\n{"score": 120, "reasons": []}\n以上。')
    assert with_text["score"] == 100

    clamped = parse_match_response('{"score": -5}')
    assert clamped["score"] == 0

    assert parse_match_response("not json") is None
    assert parse_match_response('{"reasons": []}') is None
    assert parse_match_response("") is None
    assert parse_match_response("[1, 2]") is None


class FakeLLM:
    configured = True

    def __init__(self, response: str):
        self.response = response
        self.calls = 0

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        self.calls += 1
        return self.response


class DisabledLLM:
    configured = False

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        raise AssertionError("未配置 API Key 时不应发起 LLM 请求")


def test_job_filter_parses_fenced_response_and_threshold():
    job = {"title": "Java 后端", "desc": "负责 Java 后端服务开发，要求熟悉 Spring Boot 与 MySQL。", "link": "x"}
    llm = FakeLLM('```json\n{"score": 85, "reasons": ["技能匹配"], "risks": ["通勤"], "recommend": true}\n```')
    flt = JobFilter(llm, "简历", threshold=70)

    result = asyncio.run(flt.match(job))

    assert result is not None
    assert result["score"] == 85
    assert result["job"] is job
    assert llm.calls == 1

    low_llm = FakeLLM('{"score": 60, "reasons": [], "risks": [], "recommend": false}')
    assert asyncio.run(JobFilter(low_llm, "简历", threshold=70).match(job)) is None


def test_job_filter_returns_none_for_unconfigured_llm():
    job = {"title": "Java 后端", "desc": "负责 Java 后端服务开发，要求熟悉 Spring Boot 与 MySQL。"}
    flt = JobFilter(DisabledLLM(), "简历")

    assert asyncio.run(flt.match(job)) is None
    assert asyncio.run(flt.batch_match([job])) == []


def test_job_filter_skips_short_description_and_invalid_json():
    llm = FakeLLM("not json")
    flt = JobFilter(llm, "简历")
    short = {"title": "Java", "desc": "太短"}
    long_job = {"title": "Java", "desc": "负责 Java 后端服务开发，要求熟悉 Spring Boot 与 MySQL。"}

    assert asyncio.run(flt.match(short)) is None
    assert llm.calls == 0
    assert asyncio.run(flt.match(long_job)) is None
    assert llm.calls == 1


def test_web_health_and_cli_parser(tmp_path, monkeypatch):
    db_path = tmp_path / "health.db"
    monkeypatch.setattr(web, "load_config_sync", lambda: {"database": {"path": str(db_path)}})

    r = TestClient(web.app).get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["db"] == "ok"

    args = web._parse_cli([])
    assert (args.command, args.host, args.port) == ("start", "127.0.0.1", 8800)
    args = web._parse_cli(["start", "--host", "0.0.0.0", "--port", "9000"])
    assert (args.host, args.port) == ("0.0.0.0", 9000)
    with pytest.raises(SystemExit):
        web._parse_cli(["unknown"])
