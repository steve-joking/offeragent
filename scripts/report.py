#!/usr/bin/env python3
"""
投递复盘报告脚本 — 只读读取 offeragent 的 SQLite 数据库，输出 Markdown 洞察报告。

用法:
    python scripts/report.py --db data/offeragent.db --out report.md
    python scripts/report.py --db data/offeragent.db --top 10
"""

from __future__ import annotations

import argparse
import ast
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

SCORE_BANDS = [
    ("高度匹配 (85+)", lambda s: s >= 85),
    ("良好匹配 (70-84)", lambda s: 70 <= s < 85),
    ("部分匹配 (50-69)", lambda s: 50 <= s < 70),
    ("不匹配 (<50)", lambda s: s < 50),
]


def connect_readonly(db_path: str | Path) -> sqlite3.Connection:
    """以只读方式打开 SQLite；数据库不存在时抛出 FileNotFoundError。"""
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"数据库不存在: {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_list(raw: str | None) -> list:
    """容错解析 reasons / risks 字段（可能是 JSON 或 Python 列表字符串）。"""
    if not raw:
        return []
    text = str(raw).strip()
    for loader in (json.loads, ast.literal_eval):
        try:
            value = loader(text)
            if isinstance(value, (list, tuple)):
                return [str(x) for x in value if str(x).strip()]
        except Exception:
            continue
    return [text] if text else []


def load_snapshot(db_path: str | Path) -> dict:
    """读取职位、最新评分与投递记录，返回纯 dict 快照（便于测试与渲染）。"""
    conn = connect_readonly(db_path)
    try:
        jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id")]
        # 每个职位取最新一条评分
        scores: dict[int, dict] = {}
        for row in conn.execute("SELECT * FROM job_scores ORDER BY id"):
            scores[row["job_id"]] = dict(row)
        applications = [
            dict(r)
            for r in conn.execute(
                """SELECT a.id, a.job_id, a.status, a.applied_at, a.note,
                          j.title, j.company, j.salary, j.location, j.platform
                   FROM applications a
                   LEFT JOIN jobs j ON j.id = a.job_id
                   ORDER BY a.applied_at DESC, a.id DESC"""
            )
        ]
    finally:
        conn.close()
    return {"jobs": jobs, "scores": scores, "applications": applications}


def build_report(data: dict, top: int = 5, now: datetime | None = None) -> str:
    """根据快照生成 Markdown 文本报告。"""
    jobs = data.get("jobs", [])
    scores = {int(k): v for k, v in data.get("scores", {}).items()}
    apps = data.get("applications", [])

    total_jobs = len(jobs)
    scored = [scores[j["id"]] for j in jobs if j["id"] in scores and scores[j["id"]].get("score") is not None]
    score_values = [int(s["score"]) for s in scored]
    avg_score = round(sum(score_values) / len(score_values), 1) if score_values else None
    max_score = max(score_values) if score_values else None

    app_status = Counter(a.get("status") or "unknown" for a in apps)
    applied_cnt = app_status.get("applied", 0)
    failed_cnt = sum(v for k, v in app_status.items() if k not in ("applied", "pending"))
    finished = applied_cnt + failed_cnt
    success_rate = round(applied_cnt / finished * 100, 1) if finished else None
    scored_over_70 = sum(1 for v in score_values if v >= 70)
    apply_rate = round(applied_cnt / scored_over_70 * 100, 1) if scored_over_70 else None

    lines: list[str] = []
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    lines.append("# offeragent 投递复盘报告")
    lines.append("")
    lines.append(f"> 生成时间：{stamp}　｜　职位 {total_jobs} 条　｜　投递记录 {len(apps)} 条")
    lines.append("")

    lines.append("## 一、总览")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("| --- | --- |")
    lines.append(f"| 已抓取职位 | {total_jobs} |")
    lines.append(f"| 已评分职位 | {len(scored)} |")
    lines.append(f"| 平均分 / 最高分 | {avg_score if avg_score is not None else '-'} / {max_score if max_score is not None else '-'} |")
    lines.append(f"| 70 分以上职位 | {scored_over_70} |")
    lines.append(f"| 已投递成功 | {applied_cnt} |")
    lines.append(f"| 投递失败 | {failed_cnt} |")
    lines.append(f"| 投递成功率 | {str(success_rate) + '%' if success_rate is not None else '-'} |")
    lines.append(f"| 高分职位转化率 | {str(apply_rate) + '%' if apply_rate is not None else '-'} |")
    lines.append("")

    lines.append("## 二、平台分布")
    lines.append("")
    if jobs:
        lines.append("| 平台 | 职位数 | 已评分 | 平均分 |")
        lines.append("| --- | --- | --- | --- |")
        for platform, cnt in Counter(j.get("platform") or "未知" for j in jobs).most_common():
            p_scores = [
                int(scores[j["id"]]["score"])
                for j in jobs
                if (j.get("platform") or "未知") == platform
                and j["id"] in scores
                and scores[j["id"]].get("score") is not None
            ]
            p_avg = round(sum(p_scores) / len(p_scores), 1) if p_scores else "-"
            lines.append(f"| {platform} | {cnt} | {len(p_scores)} | {p_avg} |")
    else:
        lines.append("（暂无职位数据）")
    lines.append("")

    lines.append("## 三、评分分布")
    lines.append("")
    if score_values:
        lines.append("| 区间 | 数量 | 占比 |")
        lines.append("| --- | --- | --- |")
        for label, cond in SCORE_BANDS:
            cnt = sum(1 for v in score_values if cond(v))
            pct = round(cnt / len(score_values) * 100, 1)
            lines.append(f"| {label} | {cnt} | {pct}% |")
    else:
        lines.append("（暂无评分数据）")
    lines.append("")

    lines.append(f"## 四、高分职位 Top {top}")
    lines.append("")
    ranked = sorted(
        [j for j in jobs if j["id"] in scores and scores[j["id"]].get("score") is not None],
        key=lambda j: int(scores[j["id"]]["score"]),
        reverse=True,
    )[:top]
    if ranked:
        lines.append("| 排名 | 分数 | 职位 | 公司 | 薪资 | 城市 | 推荐 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for idx, j in enumerate(ranked, 1):
            s = scores[j["id"]]
            lines.append(
                f"| {idx} | {s['score']} | {_md(j.get('title'))} | {_md(j.get('company'))} | "
                f"{_md(j.get('salary'))} | {_md(j.get('location'))} | {'是' if s.get('recommend') else '否'} |"
            )
    else:
        lines.append("（暂无已评分职位）")
    lines.append("")

    lines.append("## 五、投递漏斗与待处理")
    lines.append("")
    if apps:
        lines.append("| 状态 | 数量 |")
        lines.append("| --- | --- |")
        for status, cnt in app_status.most_common():
            lines.append(f"| {status} | {cnt} |")
        lines.append("")
        need_retry = [a for a in apps if a.get("status") not in ("applied", "pending")]
        if need_retry:
            lines.append("### 需重试的投递")
            lines.append("")
            lines.append("| 职位 | 公司 | 状态 | 备注 |")
            lines.append("| --- | --- | --- | --- |")
            for a in need_retry:
                lines.append(
                    f"| {_md(a.get('title'))} | {_md(a.get('company'))} | {_md(a.get('status'))} | {_md(a.get('note'))} |"
                )
        else:
            lines.append("所有投递均已成功，无需重试。")
    else:
        lines.append("（暂无投递记录）")
    lines.append("")
    return "\n".join(lines)


def _md(value) -> str:
    """转义 Markdown 表格里的竖线与空值。"""
    if value is None:
        return "-"
    text = str(value).replace("\n", " ").replace("|", "\\|").strip()
    return text or "-"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 offeragent 投递复盘 Markdown 报告")
    parser.add_argument("--db", default="data/offeragent.db", help="SQLite 数据库路径（默认 data/offeragent.db）")
    parser.add_argument("--out", default="", help="输出 Markdown 文件路径；缺省打印到标准输出")
    parser.add_argument("--top", type=int, default=5, help="高分职位展示条数（默认 5）")
    args = parser.parse_args(argv)

    try:
        snapshot = load_snapshot(args.db)
    except FileNotFoundError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 2
    except sqlite3.Error as e:
        print(f"[错误] 无法读取数据库: {e}", file=sys.stderr)
        return 2

    text = build_report(snapshot, top=max(1, args.top))
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"报告已生成: {out_path}（{len(snapshot['jobs'])} 个职位 / {len(snapshot['applications'])} 条投递）")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
