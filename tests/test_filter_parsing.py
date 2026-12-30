"""filter.py 的 LLM 输出解析与分数归一化测试（不联网）。"""

import asyncio

import pytest

from src.filter import (
    JobFilter,
    normalize_score,
    parse_llm_json,
)


class FakeLLM:
    """返回固定文本的假 LLM。"""

    def __init__(self, reply: str):
        self.reply = reply
        self.calls = 0

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        self.calls += 1
        return self.reply


class BoomLLM:
    """模拟网络/鉴权异常。"""

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        raise RuntimeError("401 Unauthorized")


JOB = {
    "title": "Java后端开发",
    "company": "某科技有限公司",
    "salary": "15-25K",
    "desc": "负责后端服务开发，熟悉 Spring Boot、MySQL、Redis，3 年以上经验。",
}

RESUME = "计算机专业本科，熟悉 Java、Spring Boot、MySQL。"


def run(coro):
    return asyncio.run(coro)


# ---------- parse_llm_json ----------

def test_parse_plain_json():
    assert parse_llm_json('{"score": 85}') == {"score": 85}


def test_parse_json_in_code_fence():
    text = '```json\n{"score": 88, "recommend": true}\n```'
    assert parse_llm_json(text) == {"score": 88, "recommend": True}


def test_parse_json_after_explanation():
    text = '好的，分析结果如下：\n{"score": 72, "reasons": ["技能匹配"]}\n希望有帮助。'
    data = parse_llm_json(text)
    assert data is not None
    assert data["score"] == 72


def test_parse_json_with_braces_in_string():
    text = '{"score": 60, "reasons": ["JD 里写了 {Spring} 相关"]}'
    data = parse_llm_json(text)
    assert data is not None
    assert data["score"] == 60


def test_parse_returns_none_for_prose():
    assert parse_llm_json("这个职位看起来挺合适的，建议投递。") is None


def test_parse_returns_none_for_empty():
    assert parse_llm_json("") is None
    assert parse_llm_json("   ") is None


# ---------- normalize_score ----------

@pytest.mark.parametrize("raw,expected", [
    (85, 85),
    (85.4, 85),
    (85.6, 86),
    ("85", 85),
    ("85分", 85),
    ("评分：85/100", 85),
    (120, 100),
    (-5, 0),
    (True, None),
    (None, None),
    ("", None),
    ("很高", None),
])
def test_normalize_score(raw, expected):
    assert normalize_score(raw) == expected


# ---------- JobFilter.match ----------

def test_match_accepts_fenced_json():
    llm = FakeLLM('```json\n{"score": 90, "reasons": ["技能吻合"], "risks": [], "recommend": true}\n```')
    result = run(JobFilter(llm, RESUME, threshold=70).match(dict(JOB)))
    assert result is not None
    assert result["score"] == 90
    assert result["recommend"] is True
    assert result["reasons"] == ["技能吻合"]
    assert result["job"]["title"] == "Java后端开发"


def test_match_score_as_string_is_parsed():
    llm = FakeLLM('{"score": "82分", "reasons": "技能匹配, 经验接近", "recommend": "true"}')
    result = run(JobFilter(llm, RESUME, threshold=70).match(dict(JOB)))
    assert result is not None
    assert result["score"] == 82
    assert result["reasons"] == ["技能匹配", "经验接近"]
    assert result["recommend"] is True


def test_match_below_threshold_returns_none():
    llm = FakeLLM('{"score": 55, "reasons": ["经验不足"]}')
    assert run(JobFilter(llm, RESUME, threshold=70).match(dict(JOB))) is None


def test_match_invalid_json_returns_none():
    llm = FakeLLM("我觉得这个岗位一般般。")
    assert run(JobFilter(llm, RESUME, threshold=70).match(dict(JOB))) is None


def test_match_missing_score_returns_none():
    llm = FakeLLM('{"reasons": ["说不上来"]}')
    assert run(JobFilter(llm, RESUME, threshold=70).match(dict(JOB))) is None


def test_match_llm_exception_returns_none():
    """LLM 抛异常时不应让整批任务崩溃。"""
    assert run(JobFilter(BoomLLM(), RESUME, threshold=70).match(dict(JOB))) is None


def test_match_short_jd_is_skipped_without_calling_llm():
    llm = FakeLLM('{"score": 99}')
    job = {"title": "太短的职位", "desc": "短"}
    assert run(JobFilter(llm, RESUME, threshold=70).match(job)) is None
    assert llm.calls == 0


def test_batch_match_sorted_by_score():
    class MultiLLM:
        def __init__(self):
            self.replies = [
                '{"score": 75, "reasons": []}',
                '{"score": 92, "reasons": []}',
            ]

        async def chat(self, prompt, system_prompt=""):
            return self.replies.pop(0)

    jobs = [dict(JOB), dict(JOB, title="另一个职位")]
    results = run(JobFilter(MultiLLM(), RESUME, threshold=70).batch_match(jobs))
    assert [r["score"] for r in results] == [92, 75]
