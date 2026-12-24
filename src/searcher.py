"""
搜索模块 — 在招聘平台上搜索指定关键词的职位。
"""

import logging
import urllib.parse

from src.cdp_client import CDPClient

logger = logging.getLogger(__name__)

ZHAOPIN_SEARCH_URL = "https://sou.zhaopin.com/?kw={keyword}"

# 智联招聘城市编码（搜索链接中的 jl 参数），可在后续按需补充
CITY_CODES = {
    "北京": "530",
    "上海": "538",
    "广州": "763",
    "深圳": "765",
    "杭州": "653",
    "成都": "801",
    "武汉": "736",
    "南京": "635",
    "西安": "854",
    "苏州": "639",
    "天津": "605",
    "重庆": "551",
    "长沙": "749",
    "郑州": "719",
    "青岛": "702",
    "大连": "600",
    "厦门": "682",
    "合肥": "664",
    "福州": "681",
    "济南": "704",
    "沈阳": "599",
    "哈尔滨": "598",
    "长春": "597",
    "昆明": "831",
    "南昌": "780",
    "南宁": "826",
    "太原": "589",
    "石家庄": "588",
    "贵阳": "842",
}


def resolve_city_code(city: str = "") -> str:
    """把城市名（可带「市」后缀）或数字城市编码解析为智联 jl 参数，无法识别返回空串。"""
    city = (city or "").strip()
    if not city:
        return ""
    if city.isdigit():
        return city
    name = city[:-1] if city.endswith("市") and len(city) > 2 else city
    return CITY_CODES.get(name, "")


def build_search_urls(keywords: list[str], city: str = "") -> list[dict]:
    """生成各平台的搜索链接列表，city 非空时按城市筛选（智联 jl 参数）。"""
    code = resolve_city_code(city)
    if city and not code:
        logger.warning(f"未识别的城市「{city}」，将按全国范围搜索")

    urls = []
    for kw in keywords:
        url = f"https://sou.zhaopin.com/?kw={_encode_kw(kw)}"
        if code:
            url += f"&jl={code}"
        urls.append({
            "platform": "zhaopin",
            "keyword": kw,
            "url": url,
        })
    return urls


def _encode_kw(keyword: str) -> str:
    """将中文关键词转为 URL 编码，智联招聘用 kw 参数。"""
    return urllib.parse.quote(keyword)


async def search_and_get_page_info(
    client: CDPClient, target_id: str
) -> dict:
    """获取当前搜索结果页的基本信息。"""
    info = await client.info(target_id)
    return {"url": info.get("url"), "title": info.get("title")}
