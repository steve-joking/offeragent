"""
CDP Proxy HTTP 客户端 — 封装对 localhost:3456 的所有 API 调用。
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CDP_SCRIPTS = PROJECT_ROOT / "scripts" / "cdp-proxy"
CHECK_DEPS = CDP_SCRIPTS / "check-deps.mjs"
DEFAULT_PROXY_PORT = 3456
PROXY_HOST = "127.0.0.1"


def resolve_proxy_port() -> int:
    """读取 CDP_PROXY_PORT，与 cdp-proxy.mjs / check-deps.mjs 保持同一端口。"""
    raw = os.getenv("CDP_PROXY_PORT", "").strip()
    if not raw:
        return DEFAULT_PROXY_PORT
    try:
        port = int(raw)
    except ValueError:
        return DEFAULT_PROXY_PORT
    return port if 0 < port < 65536 else DEFAULT_PROXY_PORT


PROXY_PORT = resolve_proxy_port()
BASE_URL = f"http://{PROXY_HOST}:{PROXY_PORT}"

# Node.js 路径（自动检测，兼容 macOS / Windows / Linux）
def _detect_node() -> str | None:
    """按优先级查找 node 可执行文件。"""
    import shutil

    override = (os.getenv("NODE_BINARY") or os.getenv("OFFERAGENT_NODE") or "").strip()
    if override and Path(override).is_file():
        return override

    # 优先使用 PATH 中的 node（nvm / fnm / 官方安装包等）
    found = shutil.which("node")
    if found:
        return found

    candidates: list[str] = []
    # Windows 常见路径
    if sys.platform == "win32":
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        appdata = os.environ.get("APPDATA", "")
        candidates = [
            str(Path(prog_files) / "nodejs" / "node.exe"),
            str(Path(prog_files_x86) / "nodejs" / "node.exe"),
            str(Path(appdata) / "npm" / "node.exe"),
        ]
    # macOS 常见路径
    elif sys.platform == "darwin":
        candidates = [
            "/opt/homebrew/bin/node",
            "/usr/local/bin/node",
            "/usr/bin/node",
        ]
    # Linux 常见路径
    else:
        candidates = [
            "/usr/local/bin/node",
            "/usr/bin/node",
        ]

    for c in candidates:
        if Path(c).is_file():
            return c

    return None


NODE_PATH = _detect_node()


class CDPClient:
    """浏览器 CDP Proxy 的 Python 客户端。"""

    def __init__(self, browser: str = "chrome", port: int | None = None):
        self.browser = browser
        if port is not None and 0 < port < 65536:
            self.port = port
        else:
            self.port = resolve_proxy_port()
        self.base_url = f"http://{PROXY_HOST}:{self.port}"
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30))

    # ---- 生命周期 ----

    async def is_proxy_alive(self) -> bool:
        """检查 CDP Proxy 是否已在运行。"""
        try:
            r = await self._client.get(f"{self.base_url}/health", timeout=3)
            data = r.json()
            return data.get("status") == "ok" and data.get("connected") is True
        except Exception:
            return False

    async def start_proxy(self) -> bool:
        """启动 CDP Proxy（如已运行则复用，否则通过 check-deps.mjs 启动）。"""
        # 先检查是否已在运行
        if await self.is_proxy_alive():
            return True

        if not NODE_PATH:
            raise RuntimeError(
                "未找到 Node.js（CDP Proxy 需要 Node.js 22+）。请先安装 Node.js，"
                "或通过环境变量 NODE_BINARY 指定 node 可执行文件路径。"
            )

        # 把当前客户端使用的端口透传给 check-deps / cdp-proxy，保证两端一致
        env = os.environ.copy()
        env["CDP_PROXY_PORT"] = str(self.port)
        # 用 asyncio 子进程避免阻塞事件循环
        proc = await asyncio.create_subprocess_exec(
            NODE_PATH, str(CHECK_DEPS), "--browser", self.browser,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError("CDP Proxy 启动超时 (30s)")

        if proc.returncode != 0:
            stdout_text = stdout.decode("utf-8", errors="replace")
            stderr_text = stderr.decode("utf-8", errors="replace")
            raise RuntimeError(
                f"CDP Proxy 启动失败 (exit {proc.returncode}):\n"
                f"{stdout_text}\n{stderr_text}"
            )
        # 等待 proxy 完全就绪
        for i in range(15):
            if await self.is_proxy_alive():
                return True
            await asyncio.sleep(0.5)
        raise RuntimeError("CDP Proxy 启动后无法连接")

    async def close(self):
        await self._client.aclose()

    # ---- Tab 管理 ----

    async def new_tab(self, url: str) -> str:
        """创建新 tab，返回 targetId。"""
        r = await self._client.post(f"{self.base_url}/new", content=url.encode())
        r.raise_for_status()
        return r.json()["targetId"]

    async def close_tab(self, target_id: str) -> None:
        r = await self._client.get(f"{self.base_url}/close", params={"target": target_id})
        r.raise_for_status()

    async def list_tabs(self) -> Any:
        r = await self._client.get(f"{self.base_url}/targets")
        r.raise_for_status()
        return r.json()

    # ---- 导航 ----

    async def navigate(self, target_id: str, url: str) -> None:
        r = await self._client.post(
            f"{self.base_url}/navigate",
            params={"target": target_id},
            content=url.encode(),
        )
        r.raise_for_status()

    async def info(self, target_id: str) -> dict:
        r = await self._client.get(f"{self.base_url}/info", params={"target": target_id})
        r.raise_for_status()
        return r.json()

    # ---- 脚本执行 ----

    async def eval(self, target_id: str, code: str) -> Any:
        """在页面中执行 JS 代码并返回结果。"""
        r = await self._client.post(
            f"{self.base_url}/eval",
            params={"target": target_id},
            content=code.encode(),
        )
        r.raise_for_status()
        result = r.json()
        # 返回值在 {"value": ...} 中
        if isinstance(result, dict) and "value" in result:
            return result["value"]
        return result

    # ---- 交互 ----

    async def click(self, target_id: str, selector: str) -> None:
        r = await self._client.post(
            f"{self.base_url}/click",
            params={"target": target_id},
            content=selector.encode(),
        )
        r.raise_for_status()

    async def click_at(self, target_id: str, selector: str) -> None:
        """真实鼠标点击（用于触发文件对话框等）。"""
        r = await self._client.post(
            f"{self.base_url}/clickAt",
            params={"target": target_id},
            content=selector.encode(),
        )
        r.raise_for_status()

    async def scroll(self, target_id: str, y: int = 1000) -> None:
        r = await self._client.get(f"{self.base_url}/scroll", params={"target": target_id, "y": str(y)})
        r.raise_for_status()

    # ---- 截图 ----

    async def screenshot(self, target_id: str, filepath: str = None) -> bytes | None:
        params = {"target": target_id}
        if filepath:
            params["file"] = filepath
        r = await self._client.get(f"{self.base_url}/screenshot", params=params)
        r.raise_for_status()
        return r.content
