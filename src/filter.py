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


def parse_match_response(response: str) -> dict[str, Any] | None:
    """解析 LLM 返回的匹配结果，兼容 Markdown 代码块与前后说明文字。

    返回标准化后的字典（score 为 0-100 的整数，reasons/risks 为字符串列表，
    recommend 为布尔值）；无法解析时返回 None。
    """
    text = (response or "").strip()
    if not text:
        return None
    # 去掉 ```json ... ``` 代码块包裹
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()

    data: Any = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                return None
    if not isinstance(data, dict):
        return None

    try:
        score = int(float(data.get("score")))
    except (TypeError, ValueError):
        return None

    def _str_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value]
        return [str(value)]

    recommend = data.get("recommend", False)
    if isinstance(recommend, str):
        recommend = recommend.strip().lower() in ("true", "1", "yes", "是")
    return {
        "score": max(0, min(100, score)),
        "reasons": _str_list(data.get("reasons")),
        "risks": _str_list(data.get("risks")),
        "recommend": bool(recommend),
    }


class JobFilter:
    """职位筛选器。"""

    def __init__(self, llm: LLMClient, resume: str, threshold: int = 70):
        self.llm = llm
        self.resume = resume
        self.threshold = threshold

    async def match(self, job: dict) -> dict | None:
        """匹配单个职位，返回评分结果或 None（未配置/失败/低于阈值）。"""
        if not getattr(self.llm, "configured", False):
            logger.debug("LLM 未配置 API Key，跳过匹配")
            return None

        jd = job.get("desc", "") or job.get("pageText", "") or str(job)
        if not jd or len(jd) < 20:
            logger.debug(f"JD 内容过短，跳过: {job.get('title', '')}")
            return None

        prompt = MATCH_PROMPT.format(resume=self.resume, job_description=jd)
        try:
            response = await self.llm.chat(prompt)
        except Exception as e:
            logger.warning(f"LLM 调用失败: {e}")
            return None

        result = parse_match_response(response)
        if result is None:
            logger.warning(f"LLM 返回无法解析为 JSON: {str(response)[:120]}")
            return None

        result["job"] = job
        logger.info(
            f"[{result.get('score', 0)}分] {job.get('title', 'N/A')} "
            f"| {job.get('company', 'N/A')} | {job.get('salary', 'N/A')}"
        )
        return result if result.get("score", 0) >= self.threshold else None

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
