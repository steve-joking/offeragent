"""
投递模块 — 自动在招聘平台上点击"立即投递"并处理确认弹窗。
"""

import asyncio
import json
import logging
import random

from src.cdp_client import CDPClient

logger = logging.getLogger(__name__)

# 投递按钮的常见选择器（按优先级，必须是合法 CSS 选择器）
APPLY_SELECTORS = [
    "button.apply-btn",
    ".apply-btn",
    "button[class*='apply']",
    "a[class*='apply']",
    "button[class*='send']",
    "[class*='send-btn']",
]

# 确认弹窗按钮
CONFIRM_SELECTORS = [
    "button.dialog-ok",
    ".dialog-ok",
    ".confirm-btn",
    "button[class*='confirm']",
]

# 招聘网站常用按钮文案（CSS 选择器匹配不到时按文本兜底）
APPLY_TEXTS = ["立即投递", "投递简历", "申请职位", "立即申请"]
CONFIRM_TEXTS = ["确定", "确认投递", "确认"]

# 在页面中选择可见且文本匹配的按钮并点击
CLICK_BY_TEXT_JS = """
(() => {
  const keywords = %s;
  const selector = 'button, a, [role="button"], input[type="button"], input[type="submit"], [class*="btn"]';
  const nodes = Array.from(document.querySelectorAll(selector));
  for (const kw of keywords) {
    for (const el of nodes) {
      const text = (el.innerText || el.value || '').trim();
      if (!text || text.length > 24 || !text.includes(kw)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      el.scrollIntoView({ block: 'center' });
      el.click();
      return JSON.stringify({ clicked: true, text: text.slice(0, 50) });
    }
  }
  return JSON.stringify({ clicked: false });
})()
"""


class Applicant:
    """职位投递器。"""

    def __init__(self, client: CDPClient, interval: float = 5):
        self.client = client
        self.interval = interval

    async def _click_selector(self, target_id: str, selector: str) -> bool:
        """尝试通过 CSS 选择器点击，失败返回 False。"""
        try:
            await self.client.click(target_id, selector)
            return True
        except Exception as e:
            logger.debug(f"选择器点击失败 {selector}: {e}")
            return False

    async def _click_text(self, target_id: str, keywords: list[str]) -> bool:
        """按按钮文案在页面中查找并点击，失败返回 False。"""
        code = CLICK_BY_TEXT_JS % json.dumps(keywords, ensure_ascii=False)
        try:
            raw = await self.client.eval(target_id, code)
            data = json.loads(raw) if isinstance(raw, str) else raw
            return bool(isinstance(data, dict) and data.get("clicked"))
        except Exception as e:
            logger.debug(f"按文案点击失败 {keywords}: {e}")
            return False

    async def _click_first(self, target_id: str, selectors: list[str], texts: list[str]) -> bool:
        """先按 CSS 选择器、再按按钮文案依次尝试点击。"""
        for sel in selectors:
            if await self._click_selector(target_id, sel):
                return True
        return await self._click_text(target_id, texts)

    async def apply(self, target_id: str, job: dict) -> bool:
        """在指定 tab 中投递一个职位。返回是否投递成功。"""
        job_title = job.get("title", "Unknown")
        job_url = job.get("link", "")
        logger.info(f"开始投递: {job_title}")

        # 1. 如果有关联链接，先导航到详情页
        if job_url:
            await self.client.navigate(target_id, job_url)
            await asyncio.sleep(2)

        # 2. 尝试点击投递按钮（CSS 选择器 + 按钮文案兜底）
        clicked = await self._click_first(target_id, APPLY_SELECTORS, APPLY_TEXTS)
        if not clicked:
            logger.warning(f"未找到投递按钮: {job_title}")
            return False
        logger.debug(f"投递按钮点击成功: {job_title}")

        # 3. 等待弹窗出现并确认（无弹窗说明可能已直接投递成功）
        await asyncio.sleep(1)
        confirmed = await self._click_first(target_id, CONFIRM_SELECTORS, CONFIRM_TEXTS)
        if confirmed:
            logger.info(f"投递确认成功: {job_title}")
        else:
            logger.info(f"投递完成（无弹窗）: {job_title}")
        return True

    async def apply_one(self, job: dict) -> bool:
        """投递单个职位（自动创建并关闭独立 tab）。"""
        tab = None
        try:
            tab = await self.client.new_tab("about:blank")
            return await self.apply(tab, job)
        except Exception as e:
            logger.warning(f"投递异常: {job.get('title', 'Unknown')}: {e}")
            return False
        finally:
            if tab:
                try:
                    await self.client.close_tab(tab)
                except Exception:
                    pass

    async def apply_jobs(self, jobs: list[dict], max_per_day: int = 30) -> list[dict]:
        """批量投递并返回每个职位的投递结果：[{'job': job, 'success': bool}]。"""
        results: list[dict] = []
        tab = await self.client.new_tab("about:blank")
        try:
            for job in jobs[:max_per_day]:
                try:
                    ok = await self.apply(tab, job)
                except Exception as e:
                    logger.warning(f"投递异常: {job.get('title', 'Unknown')}: {e}")
                    ok = False
                results.append({"job": job, "success": ok})

                # 随机间隔防反爬
                delay = self.interval + random.uniform(1, 5)
                logger.debug(f"等待 {delay:.1f}s")
                await asyncio.sleep(delay)
        finally:
            try:
                await self.client.close_tab(tab)
            except Exception:
                pass
        return results

    async def apply_batch(
        self, jobs: list[dict], max_per_day: int = 30
    ) -> tuple[int, int]:
        """批量投递职位。返回 (成功数, 失败数)。"""
        results = await self.apply_jobs(jobs, max_per_day=max_per_day)
        success = sum(1 for r in results if r["success"])
        return success, len(results) - success
