"""
环境变量加载模块 — 解析项目根目录的 .env 文件（零第三方依赖）。

README 中要求 cp .env.example .env 并填写 API Key，但原实现没有任何代码读取
.env，导致用户按文档操作后仍然报 "Missing credentials"。此模块在入口启动时
自动加载 .env，且不会覆盖已经存在的环境变量。
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


def parse_env_content(content: str) -> dict[str, str]:
    """解析 .env 文本为键值字典（忽略空行与 # 注释，去掉成对引号）。"""
    values: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def load_env_file(path: str | Path | None = None, override: bool = False) -> list[str]:
    """读取 .env 文件并写入 os.environ，返回本次写入的变量名列表。

    默认不覆盖已存在的环境变量（显式 export / 平台注入优先）。
    """
    env_path = Path(path) if path is not None else DEFAULT_ENV_PATH
    if not env_path.is_file():
        return []
    try:
        content = env_path.read_text(encoding="utf-8")
    except OSError:
        return []

    loaded: list[str] = []
    for key, value in parse_env_content(content).items():
        if override or key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
