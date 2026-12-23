"""批量评分并发控制测试（对应 config.yaml 的 llm.batch_size）。"""

import asyncio
import json
import unittest

from src.filter import JobFilter


class _ConcurrencyProbeLLM:
    """记录同时进行中的 chat 调用数，用于验证并发上限。"""

    def __init__(self, delay: float = 0.05, fail_marker: str = ""):
        self.delay = delay
        self.fail_marker = fail_marker
        self.active = 0
        self.max_active = 0
        self.calls = 0

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        self.calls += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            if self.fail_marker and self.fail_marker in prompt:
                raise RuntimeError("模拟 LLM 调用失败")
            score = 90 if "高级" in prompt else 75
            return json.dumps({"score": score, "reasons": ["匹配"], "risks": [], "recommend": True})
        finally:
            self.active -= 1


def _make_jobs(n: int, prefix: str = "后端开发工程师") -> list[dict]:
    return [
        {
            "title": f"{prefix}{i}",
            "company": f"公司{i}",
            "desc": f"岗位{i}：负责后端服务设计与开发，要求熟练掌握 Python、MySQL、Redis，有高并发经验优先。",
        }
        for i in range(n)
    ]


class BatchMatchConcurrencyTest(unittest.TestCase):
    def test_serial_when_concurrency_is_one(self):
        llm = _ConcurrencyProbeLLM()
        job_filter = JobFilter(llm, "简历", threshold=70, concurrency=1)
        results = asyncio.run(job_filter.batch_match(_make_jobs(4)))
        self.assertEqual(len(results), 4)
        self.assertEqual(llm.max_active, 1)

    def test_concurrent_respects_limit(self):
        llm = _ConcurrencyProbeLLM(delay=0.05)
        job_filter = JobFilter(llm, "简历", threshold=70, concurrency=3)
        results = asyncio.run(job_filter.batch_match(_make_jobs(8)))
        self.assertEqual(len(results), 8)
        self.assertEqual(llm.calls, 8)
        self.assertGreaterEqual(llm.max_active, 2, "并发评分应同时发起多个 LLM 请求")
        self.assertLessEqual(llm.max_active, 3, "并发数不得超过 batch_size")

    def test_results_sorted_by_score_desc(self):
        llm = _ConcurrencyProbeLLM(delay=0.02)
        job_filter = JobFilter(llm, "简历", threshold=70, concurrency=4)
        jobs = _make_jobs(6)
        jobs[0]["desc"] += "高级岗位"
        jobs[3]["desc"] += "高级岗位"
        results = asyncio.run(job_filter.batch_match(jobs))
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(scores[0], 90)

    def test_one_failed_job_does_not_break_batch(self):
        jobs = _make_jobs(3)
        jobs[1]["desc"] += "BOOM"
        llm = _ConcurrencyProbeLLM(delay=0.02, fail_marker="BOOM")
        job_filter = JobFilter(llm, "简历", threshold=70, concurrency=3)
        results = asyncio.run(job_filter.batch_match(jobs))
        self.assertEqual(len(results), 2)
        self.assertNotIn("BOOM", " ".join(r["job"]["desc"] for r in results))

    def test_invalid_concurrency_falls_back_to_serial(self):
        for bad in (0, -2, "abc", None):
            job_filter = JobFilter(_ConcurrencyProbeLLM(), "简历", threshold=70, concurrency=bad)
            self.assertEqual(job_filter.concurrency, 1)

    def test_empty_jobs_returns_empty_list(self):
        llm = _ConcurrencyProbeLLM()
        job_filter = JobFilter(llm, "简历", threshold=70, concurrency=3)
        self.assertEqual(asyncio.run(job_filter.batch_match([])), [])
        self.assertEqual(llm.calls, 0)


if __name__ == "__main__":
    unittest.main()
