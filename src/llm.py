"""
LLM 调用模块 — 统一的 LLM 接口封装，支持 OpenAI / Azure / 自定义 API。
"""

import os
import logging
from pathlib import Path

from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """从项目根目录 .env 补充环境变量（不覆盖已存在的环境变量）。"""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


class LLMClient:
    """LLM 客户端，兼容 OpenAI 接口协议。"""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "gpt-4o-mini",
    ):
        self.api_key = (
            api_key
            or os.getenv("OPENAI_API_KEY", "")
            or os.getenv("DEEPSEEK_API_KEY", "")
        )
        self.base_url = base_url
        self.model = model
        self._client = None
        if self.api_key:
            self._client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=base_url or None,
            )

    async def chat(self, prompt: str, system_prompt: str = "") -> str:
        """发送聊天请求，返回文本回复。未配置 API Key 时直接返回空串。"""
        if self._client is None:
            logger.warning("未配置 LLM API Key，跳过 LLM 调用")
            return ""

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.1,  # 低温度保证结果稳定
        )
        content = response.choices[0].message.content
        logger.debug(f"LLM 响应长度: {len(content) if content else 0}")
        return content or ""
