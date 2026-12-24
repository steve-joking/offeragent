import asyncio
import json
import unittest

from src.filter import JobFilter

DESC = "岗位职责：负责后端服务开发与维护，熟悉 Java、Spring Boot、MySQL。"


class FakeLLM:
    """模拟 LLM：记录并发峰值，按简历中的职级返回固定分数。"""

    def __init__(self, delay=0.03, fail_title=None):
        self.delay = delay
        self.fail_title = fail_title
        self.active = 0
        self.max_active = 0
        self.calls = 0

    async def chat(self, prompt, system_prompt=""):
        self.calls += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            if self.fail_title and self.fail_title in prompt:
                raise RuntimeError("模拟 LLM 请求失败")
            scores = {"A": 92, "B": 55, "C": 78, "D": 88, "E": 40, "F": 71}
            for key, score in scores.items():
                if f"岗位{key}" in prompt:
                    return json.dumps(
                        {"score": score, "reasons": ["ok"], "risks": [], "recommend": score >= 70}
                    )
            return "not json"
        finally:
            self.active -= 1


def make_job(key):
    return {
        "title": f"岗位{key}",
        "company": f"公司{key}",
        "salary": "20-30K",
        "desc": DESC + f"岗位{key}",
        "link": f"https://example.com/{key}",
    }


class BatchMatchTest(unittest.TestCase):
    def test_empty_jobs_returns_empty(self):
        job_filter = JobFilter(FakeLLM(), "简历", 70, batch_size=3)
        self.assertEqual(asyncio.run(job_filter.batch_match([])), [])

    def test_concurrency_is_limited_by_batch_size(self):
        llm = FakeLLM(delay=0.05)
        job_filter = JobFilter(llm, "简历", 70, batch_size=3)
        jobs = [make_job(k) for k in "ABCDEF"]
        results = asyncio.run(job_filter.batch_match(jobs))
        self.assertEqual(llm.calls, 6)
        self.assertLessEqual(llm.max_active, 3)
        self.assertGreater(llm.max_active, 1)
        self.assertEqual([r["score"] for r in results], [92, 88, 78, 71])

    def test_default_batch_size_is_five(self):
        job_filter = JobFilter(FakeLLM(), "简历", 70)
        self.assertEqual(job_filter.batch_size, 5)
        self.assertEqual(JobFilter(FakeLLM(), "简历", 70, batch_size=0).batch_size, 1)

    def test_single_failure_does_not_break_batch(self):
        llm = FakeLLM(delay=0.01, fail_title="岗位B")
        job_filter = JobFilter(llm, "简历", 70, batch_size=2)
        jobs = [make_job(k) for k in "ABC"]
        results = asyncio.run(job_filter.batch_match(jobs))
        self.assertEqual([r["job"]["title"] for r in results], ["岗位A", "岗位C"])

    def test_threshold_filters_low_scores(self):
        job_filter = JobFilter(FakeLLM(delay=0.01), "简历", 80, batch_size=2)
        jobs = [make_job(k) for k in "ACD"]
        results = asyncio.run(job_filter.batch_match(jobs))
        self.assertEqual([r["score"] for r in results], [92, 88])


if __name__ == "__main__":
    unittest.main()
