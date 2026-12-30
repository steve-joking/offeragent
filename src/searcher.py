"""
搜索模块 — 在招聘平台上搜索指定关键词的职位。
"""

import urllib.parse
import logging
from src.cdp_client import CDPClient

logger = logging.getLogger(__name__)

# 智联招聘搜索结果 URL 模式
ZHAOPIN_SEARCH_URL = "https://sou.zhaopin.com/?kw={keyword}"
# 备用：site 内搜索结果
ZHAOPIN_SITE_SEARCH = "https://www.zhaopin.com/sou/?keyword={keyword}"

# 城市编码表（常用城市，留空表示全国）
CITY_CODES = {
    "全国": "",
    "北京": "530",
    "上海": "538",
    "广州": "763",
    "深圳": "765",
    "杭州": "653",
    "成都": "801",
}


def _encode_kw(keyword: str) -> str:
    """将中文关键词转为 URL 编码。"""
    return urllib.parse.quote(keyword)


def build_search_urls(keywords: list[str], city: str = "") -> list[dict]:
    """生成各平台的搜索链接列表。

    Args:
        keywords: 搜索关键词列表。
        city: 城市名（如「广州」），留空为全国。
    """
    urls = []
    city_code = CITY_CODES.get(city.strip(), "")
    for kw in keywords:
        encoded = _encode_kw(kw)
        url = f"https://sou.zhaopin.com/?kw={encoded}"
        if city_code:
            url += f"&city={city_code}"
        urls.append({
            "platform": "zhaopin",
            "keyword": kw,
            "url": url,
        })
    return urls


async def search_and_get_page_info(
    client: CDPClient, target_id: str
) -> dict:
    """获取当前搜索结果页的基本信息。"""
    info = await client.info(target_id)
    return {"url": info.get("url"), "title": info.get("title")}
