"""
筛选引擎 — 使用 LLM 解析 JD 并与简历匹配打分。
"""

import json
import logging
import re
from typing import Any

from src.llm import LLMClient

logger = logging.getLogger(__name__)

MATCH_PROMPT = """你是一个专业的招聘匹配分析师。请根据求职者的简历和职位描述，评估匹配度。

## 评分标准 (0-100)
- 90-100: 高度匹配，核心技能 + 经验完全吻合
- 70-89: 良好匹配，主要技能对应，经验略有差距
- 50-69: 部分匹配，有基础能力但缺少关键经验
- 0-49: 不匹配，技能树差异较大

## 输出格式
只输出一个 JSON 对象，不包含其他内容：
{{"score": 85, "reasons": ["技能高度匹配", "项目经验相关"], "risks": ["期望可能不匹配"], "recommend": true}}

## 简历
{resume}

## 职位描述
{job_description}
"""

# Markdown 代码块围栏，例如 ```json ... ```
_FENCE_RE = re.compile(r"```[a-zA-Z0-9_-]*\s*(.*?)```", re.S)
# 从「85分」「85/100」这类文本里取数字
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _strip_code_fence(text: str) -> str:
    """去掉 ```json ... ``` 之类的包裹，只留内容。"""
    match = _FENCE_RE.search(text)
    return match.group(1).strip() if match else text.strip()


def _extract_json_object(text: str) -> str | None:
    """从混杂文本里抠出第一个完整的 JSON 对象（按大括号配对，跳过字符串内的括号）。"""
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def parse_llm_json(text: str) -> dict[str, Any] | None:
    """尽最大努力把 LLM 回复解析成 dict；解析不出来返回 None。

    实际调用中模型常见三种「不合规」输出，这里都兜住：
    1. 用 ```json 代码块包裹；2. 前后带「好的，结果如下：」之类的话；3. 直接给一段散文。
    """
    if not text or not str(text).strip():
        return None

    for candidate in (str(text).strip(), _strip_code_fence(str(text))):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            return data

        obj = _extract_json_object(candidate)
        if obj:
            try:
                parsed = json.loads(obj)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


def normalize_score(value: Any) -> int | None:
    """把 LLM 给的分数统一成 0-100 的整数；拿不到合法分数返回 None。

    兼容 "85"、"85分"、"85/100"、85.0、True（bool 不是分数）等情况。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        score = int(round(value))
    elif isinstance(value, str):
        match = _NUMBER_RE.search(value)
        if not match:
            return None
        score = int(round(float(match.group())))
    else:
        return None
    return max(0, min(100, score))


def _as_str_list(value: Any) -> list[str]:
    """reasons / risks 兼容 list、逗号分隔字符串、None。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        parts = re.split(r"[;\n；]+|,\s*", value)
        return [part.strip() for part in parts if part.strip()]
    return [str(value).strip()]


def _as_bool(value: Any, default: bool) -> bool:
    """recommend 兼容 true/"true"/"是"/1 等写法。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "yes", "y", "1", "是", "推荐", "强烈推荐"):
            return True
        if text in ("false", "no", "n", "0", "否", "不推荐"):
            return False
    return default


class JobFilter:
    """职位筛选器。"""

    def __init__(self, llm: LLMClient, resume: str, threshold: int = 70):
        self.llm = llm
        self.resume = resume
        self.threshold = threshold

    async def match(self, job: dict) -> dict | None:
        """匹配单个职位，返回评分结果或 None（低于阈值 / 解析失败）。"""
        jd = job.get("desc", "") or job.get("pageText", "") or str(job)
        if not jd or len(jd) < 20:
            logger.debug(f"JD 内容过短，跳过: {job.get('title', '')}")
            return None

        prompt = MATCH_PROMPT.format(resume=self.resume, job_description=jd)
        try:
            response = await self.llm.chat(prompt)
        except Exception as e:
            # LLM 网络 / 鉴权失败只影响这一条，不该打断整批评分
            logger.warning(f"LLM 调用失败，跳过 {job.get('title', 'N/A')}: {e}")
            return None

        data = parse_llm_json(response)
        if data is None:
            logger.warning(f"LLM 返回无法解析为 JSON，跳过: {job.get('title', 'N/A')}")
            return None

        score = normalize_score(data.get("score"))
        if score is None:
            logger.warning(f"LLM 返回缺少合法 score，跳过: {job.get('title', 'N/A')}")
            return None

        result = {
            "score": score,
            "reasons": _as_str_list(data.get("reasons")),
            "risks": _as_str_list(data.get("risks")),
            "recommend": _as_bool(data.get("recommend"), default=score >= self.threshold),
            "job": job,
        }

        logger.info(
            f"[{result['score']}分] {job.get('title', 'N/A')} "
            f"| {job.get('company', 'N/A')} | {job.get('salary', 'N/A')}"
        )
        return result if result["score"] >= self.threshold else None

    async def batch_match(self, jobs: list[dict]) -> list[dict]:
        """批量匹配职位。"""
        if not jobs:
            return []

        results = []
        for job in jobs:
            match = await self.match(job)
            if match:
                results.append(match)

        # 按分数降序
        results.sort(key=lambda x: x.get("score", 0), reverse=True)
        return results
