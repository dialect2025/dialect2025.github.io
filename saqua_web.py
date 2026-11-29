#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Local web UI for the MCPDict dialect condition queries.

The server exposes the 001/002/003 queries of ``dialect_condition_map.py``:
001 compares three or four character groups, 002 computes feature
proportions, and 003 evaluates expressions such as
``S:[三=山 & 三≠闪]``.  It only reads the local MCPDict cache, does not
download any dataset and does not open the 语保 data.

Examples
--------
::

    python scripts/dialect_condition_web.py
    python scripts/dialect_condition_web.py --port 8765 --open

Then open http://127.0.0.1:8765/ in a browser.  The default output directory is
``output/web``; each query gets its own subdirectory with ``result.csv``,
``summary.txt`` and ``map.png``.
"""

__author__ = "SinComp contributors"


import argparse
import contextlib
import html
import importlib.util
import io
import os
import re
import sys
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = None
OUTPUT_ROOT = None

FILE_NAMES = {"map.png", "result.csv", "summary.txt"}
JOB_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


def load_backend():
    """Load ``dialect_condition_map.py`` without requiring a package install."""

    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    path = os.path.join(HERE, "saqua_map.py")
    spec = importlib.util.spec_from_file_location("saqua_map", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def text(form, name, default=""):
    """Read a stripped form value."""

    return str(form.get(name, default)).strip()


def checked(form, name):
    """Return whether a checkbox was selected."""

    return text(form, name).lower() in {"1", "true", "on", "yes"}


def defaults():
    """Return default form values."""

    return {
        "mode": "001",
        "group_a": "南",
        "group_b": "男",
        "group_c": "兰",
        "group_d": "蓝",
        "fields": "initial,final,tone",
        "profile": "union",
        "color_map": "",
        "characters": "八,塔,插,杀,刮,桌,笔,雪,血,脚,北,百,法,节,切,铁,脱,国,福,竹,客,拍,黑,出,湿,急",
        "feature": "tone_category=陰平",
        "expression": "S:[三=山 & 三≠闪]",
        "unit": "character",
        "polyphone": "all",
        "threshold": "0.5",
        "interpolate": "none",
        "grid_size": "250",
        "interpolate_radius": "3.0",
        "contour": "",
        "bw": "",
        "clip_boundary": "",
        "map_approval": "",
        "extent": "",
        "dialect_filter": "",
        "limit": "",
        "point_size": "30",
        "dpi": "150",
        "figsize_w": "12",
        "figsize_h": "10",
        "label": "",
        "no_convert": "",
    }


def build_argv(form, output):
    """Translate form fields into command line arguments."""

    mode = text(form, "mode", "001")
    if mode not in {"001", "002", "003"}:
        raise ValueError("mode must be 001, 002 or 003")

    argv = [mode]

    if mode == "001":
        groups = [text(form, f"group_{name}") for name in ("a", "b", "c", "d")]
        groups = [group for group in groups if group]
        if len(groups) not in {3, 4}:
            raise ValueError("001 needs three or four non-empty groups")
        argv.extend(groups)
        argv.extend(["--fields", text(form, "fields", "initial,final,tone")])
        argv.extend(["--profile", text(form, "profile", "union")])
        color_map = text(form, "color_map")
        if color_map:
            argv.extend(["--color-map", color_map])
    elif mode == "002":
        characters = text(form, "characters")
        feature = text(form, "feature")
        if not characters:
            raise ValueError("002 needs a character class")
        if not feature:
            raise ValueError("002 needs a feature expression")
        argv.extend([characters, feature])
        argv.extend(["--unit", text(form, "unit", "character")])
        argv.extend(["--polyphone", text(form, "polyphone", "all")])

        threshold = text(form, "threshold")
        if threshold:
            argv.extend(["--threshold", threshold])

        interpolation = text(form, "interpolate", "none")
        if interpolation and interpolation != "none":
            argv.extend(["--interpolate", interpolation])
            argv.extend(["--grid-size", text(form, "grid_size", "250")])
            argv.extend(
                ["--interpolate-radius", text(form, "interpolate_radius", "3.0")]
            )
            if checked(form, "contour"):
                argv.append("--contour")
            if checked(form, "clip_boundary"):
                argv.append("--clip-boundary")

        if checked(form, "bw"):
            argv.append("--bw")
    else:
        expression = text(form, "expression")
        if not expression:
            raise ValueError("003 needs an expression")
        argv.append(expression)

    map_approval = text(form, "map_approval")
    if map_approval:
        argv.extend(["--map-approval", map_approval])
    extent = text(form, "extent")
    if extent:
        argv.extend(["--extent", extent])
    dialect_filter = text(form, "dialect_filter")
    if dialect_filter:
        argv.extend(["--dialect-filter", dialect_filter])
    limit = text(form, "limit")
    if limit:
        argv.extend(["--limit", limit])

    argv.extend(["--point-size", text(form, "point_size", "30")])
    argv.extend(["--dpi", text(form, "dpi", "150")])
    argv.extend(
        [
            "--figsize",
            text(form, "figsize_w", "12"),
            text(form, "figsize_h", "10"),
        ]
    )
    if checked(form, "label"):
        argv.append("--label")
    if checked(form, "no_convert"):
        argv.append("--no-convert")
    argv.extend(["--output", output])

    return mode, argv


def parse_args(argv):
    """Parse backend arguments and turn argparse exits into ValueError."""

    parser = BACKEND.build_parser()
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stderr(stderr):
            return parser.parse_args(argv)
    except SystemExit as error:
        message = stderr.getvalue().strip() or f"invalid arguments ({error.code})"
        raise ValueError(message) from error


def run_query(form):
    """Run one query and return a result dictionary."""

    started = time.perf_counter()
    job = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    job_dir = os.path.join(OUTPUT_ROOT, job)
    os.makedirs(job_dir, exist_ok=True)

    mode, argv = build_argv(form, job_dir)
    args = parse_args(argv)
    print(f"[{job}] query {mode} started", flush=True)

    if mode == "001":
        result = BACKEND.run_001(args)
        print(f"[{job}] run_001 {time.perf_counter() - started:.1f}s", flush=True)
        result.to_csv(
            os.path.join(job_dir, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        BACKEND.plot_001(result, args)
        print(f"[{job}] plot_001 {time.perf_counter() - started:.1f}s", flush=True)
        BACKEND.write_summary_001(result, args)

        counts = {key: int((result["type"] == key).sum()) for key in BACKEND.TYPE_ORDER}
        order = {key: index for index, key in enumerate(BACKEND.TYPE_ORDER)}
        result = result.assign(_order=result["type"].map(order)).sort_values(
            ["_order", "did"]
        )
        result = result.drop(columns=["_order"])
        summary = {"counts": counts, "total": len(result)}
    elif mode == "002":
        result = BACKEND.run_002(args)
        print(f"[{job}] run_002 {time.perf_counter() - started:.1f}s", flush=True)
        result.to_csv(
            os.path.join(job_dir, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        BACKEND.plot_002(result, args)
        print(f"[{job}] plot_002 {time.perf_counter() - started:.1f}s", flush=True)
        BACKEND.write_summary_002(result, args)

        ranked = result.sort_values("proportion", ascending=False, na_position="last")
        valid = ranked.dropna(subset=["proportion"])
        result = ranked
        summary = {
            "total": len(result),
            "minimum": (
                float(valid["proportion"].min()) if not valid.empty else float("nan")
            ),
            "maximum": (
                float(valid["proportion"].max()) if not valid.empty else float("nan")
            ),
            "threshold": text(form, "threshold"),
        }
        if summary["threshold"]:
            summary["selected"] = int(
                (valid["proportion"] >= float(summary["threshold"])).sum()
            )
    else:
        result = BACKEND.run_003(args)
        print(f"[{job}] run_003 {time.perf_counter() - started:.1f}s", flush=True)
        result.to_csv(
            os.path.join(job_dir, "result.csv"),
            index=False,
            encoding="utf-8-sig",
            lineterminator="\n",
        )
        BACKEND.plot_003(result, args)
        print(f"[{job}] plot_003 {time.perf_counter() - started:.1f}s", flush=True)
        BACKEND.write_summary_003(result, args)

        counts = {
            key: int((result["status"] == key).sum()) for key in BACKEND.STATUS_ORDER
        }
        order = {key: index for index, key in enumerate(BACKEND.STATUS_ORDER)}
        result = result.assign(_order=result["status"].map(order)).sort_values(
            ["_order", "did"]
        )
        result = result.drop(columns=["_order"])
        summary = {"counts": counts, "total": len(result)}

    with open(os.path.join(job_dir, "summary.txt"), encoding="utf-8") as file:
        summary_text = file.read()

    return {
        "job": job,
        "mode": mode,
        "result": result,
        "summary": summary,
        "summary_text": summary_text,
    }


def option(value, current, label=None):
    """Render one ``<option>`` element."""

    selected = " selected" if value == current else ""
    label = label if label is not None else value
    return (
        f'<option value="{html.escape(value)}"{selected}>'
        f"{html.escape(label)}</option>"
    )


def checkbox(name, current, label):
    """Render one checkbox."""

    checked_attr = " checked" if current else ""
    return (
        f'<label class="check"><input type="checkbox" name="{html.escape(name)}" '
        f'value="1"{checked_attr}> {html.escape(label)}</label>'
    )


def render_result(outcome):
    """Render the result section."""

    if outcome is None:
        return ""

    mode = outcome["mode"]
    job = outcome["job"]
    summary = outcome["summary"]
    result = outcome["result"]

    if mode == "001":
        counts = "".join(
            f'<div class="metric"><span>{html.escape(BACKEND.TYPE_LABELS[key])}'
            f"</span><strong>{value}</strong></div>"
            for key, value in summary["counts"].items()
        )
        headline = f"条件 001 · {summary['total']:,} 个方言"
    elif mode == "002":
        counts = (
            f'<div class="metric"><span>方言数</span>'
            f"<strong>{summary['total']:,}</strong></div>"
            f'<div class="metric"><span>比例范围</span>'
            f"<strong>{summary['minimum']:.3f} – {summary['maximum']:.3f}</strong></div>"
        )
        if "selected" in summary:
            counts += (
                f'<div class="metric"><span>≥ {html.escape(summary["threshold"])}'
                f"</span><strong>{summary['selected']:,}</strong></div>"
            )
        headline = f"条件 002 · {summary['total']:,} 个方言"
    else:
        counts = "".join(
            f'<div class="metric"><span>{html.escape(BACKEND.STATUS_LABELS[key])}'
            f"</span><strong>{value}</strong></div>"
            for key, value in summary["counts"].items()
        )
        headline = f"条件 003 · {summary['total']:,} 个方言"

    table = result.head(300).to_html(
        index=False,
        classes="result-table",
        border=0,
        escape=True,
        na_rep="",
    )
    preview = "\n".join(outcome["summary_text"].splitlines()[:120])
    if len(outcome["summary_text"].splitlines()) > 120:
        preview += "\n..."

    return f"""
    <section id="result" class="card result">
      <div class="result-head">
        <div>
          <p class="eyebrow">查询完成</p>
          <h2>{headline}</h2>
        </div>
        <div class="links">
          <a class="button" href="/files/{job}/result.csv">下载 CSV</a>
          <a class="button" href="/files/{job}/summary.txt">查看 summary</a>
        </div>
      </div>
      <div class="metrics">{counts}</div>
      <img class="map" src="/files/{job}/map.png" alt="查询结果地图">
      <p class="muted">只显示前 300 行；完整结果请下载 CSV。文件目录：output/web/{job}/</p>
      <div class="table-wrap">{table}</div>
      <details>
        <summary>summary.txt 预览</summary>
        <pre>{html.escape(preview)}</pre>
      </details>
    </section>
    """


def render_page(form=None, outcome=None, error=None):
    """Render the full page."""

    values = defaults()
    if form:
        values.update({key: str(value) for key, value in form.items()})

    result_html = render_result(outcome)
    if error:
        result_html = f"""
        <section class="card error">
          <h2>查询失败</h2>
          <pre>{html.escape(error)}</pre>
        </section>
        """

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MCPDict 方言条件检索</title>
<style>
  :root {{
    color-scheme: light;
    --ink: #1e293b;
    --muted: #64748b;
    --line: #dbe3ef;
    --paper: #f6f8fc;
    --accent: #2563eb;
    --accent-soft: #dbeafe;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--paper);
    color: var(--ink);
    font: 15px/1.6 "Microsoft YaHei", "Noto Sans CJK SC", system-ui, sans-serif;
  }}
  header {{
    background: linear-gradient(135deg, #0f172a, #1d4ed8);
    color: white;
    padding: 34px 24px 28px;
  }}
  header .inner, main {{ max-width: 1120px; margin: 0 auto; }}
  header h1 {{ margin: 0 0 8px; font-size: 27px; letter-spacing: .02em; }}
  header p {{ margin: 0; color: #cbd5e1; }}
  main {{ padding: 24px 18px 60px; }}
  .card {{
    background: white;
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 22px;
    margin-bottom: 20px;
    box-shadow: 0 8px 24px rgba(15, 23, 42, .04);
  }}
  h2 {{ margin: 6px 0 14px; font-size: 21px; }}
  h3 {{ margin: 20px 0 10px; font-size: 15px; color: #334155; }}
  p.muted, .muted {{ color: var(--muted); font-size: 13px; }}
  .eyebrow {{
    margin: 0;
    color: var(--accent);
    font-size: 12px;
    font-weight: 700;
    letter-spacing: .12em;
    text-transform: uppercase;
  }}
  .mode-switch {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 18px; }}
  .mode-switch label {{
    flex: 1 1 260px;
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 12px 14px;
    cursor: pointer;
    background: #fbfdff;
  }}
  .mode-switch label:has(input:checked) {{
    border-color: var(--accent);
    background: var(--accent-soft);
  }}
  .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; }}
  .grid.three {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
  label.field {{ display: block; font-size: 13px; color: #475569; }}
  label.field span {{ display: block; margin-bottom: 4px; }}
  input[type=text], input[type=number], textarea, select {{
    width: 100%;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 9px 10px;
    font: inherit;
    font-size: 14px;
    background: white;
    color: var(--ink);
  }}
  textarea {{ min-height: 76px; resize: vertical; }}
  input:focus, textarea:focus, select:focus {{
    outline: 2px solid #bfdbfe;
    border-color: var(--accent);
  }}
  .check {{ display: inline-flex; gap: 6px; align-items: center; margin: 4px 14px 4px 0; font-size: 13px; }}
  .panel {{ border-top: 1px dashed var(--line); padding-top: 10px; }}
  .hidden {{ display: none; }}
  details {{ margin-top: 16px; }}
  summary {{ cursor: pointer; color: #334155; font-weight: 600; }}
  .actions {{ display: flex; align-items: center; gap: 14px; margin-top: 20px; }}
  button, .button {{
    display: inline-block;
    border: 0;
    border-radius: 9px;
    background: var(--accent);
    color: white;
    padding: 10px 18px;
    font: inherit;
    font-weight: 700;
    text-decoration: none;
    cursor: pointer;
  }}
  button:disabled {{ opacity: .6; cursor: wait; }}
  .button.secondary {{ background: #e2e8f0; color: #1e293b; }}
  .result-head {{ display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; }}
  .links {{ display: flex; gap: 8px; align-items: center; }}
  .metrics {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 16px 0 18px; }}
  .metric {{
    min-width: 126px;
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 8px 12px;
    background: #fbfdff;
  }}
  .metric span {{ display: block; color: var(--muted); font-size: 12px; }}
  .metric strong {{ font-size: 19px; }}
  img.map {{ width: 100%; height: auto; border: 1px solid var(--line); border-radius: 10px; background: white; }}
  .table-wrap {{ overflow: auto; max-height: 460px; border: 1px solid var(--line); border-radius: 10px; margin-top: 14px; }}
  table.result-table {{ border-collapse: collapse; width: 100%; font-size: 12px; white-space: nowrap; }}
  table.result-table th, table.result-table td {{ padding: 6px 8px; border-bottom: 1px solid #edf2f7; text-align: left; }}
  table.result-table th {{ position: sticky; top: 0; background: #f1f5f9; z-index: 1; }}
  pre {{ white-space: pre-wrap; word-break: break-word; background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 9px; overflow: auto; font-size: 12px; }}
  .error {{ border-color: #fecaca; background: #fff7f7; }}
  .error pre {{ background: #7f1d1d; }}
  @media (max-width: 720px) {{
    .grid, .grid.three {{ grid-template-columns: 1fr; }}
    .result-head {{ display: block; }}
  }}
</style>
</head>
<body>
<header>
  <div class="inner">
    <h1>MCPDict 方言条件检索</h1>
    <p>SAQUA 发布版 · 本地运行 · 只读内置汉字音典缓存 · 内置标准中国地图</p>
  </div>
</header>
<main>
  <form class="card" method="post" action="/query" onsubmit="this.querySelector('button[type=submit]').disabled=true; this.querySelector('button[type=submit]').textContent='计算中…';">
    <p class="eyebrow">查询条件</p>
    <div class="mode-switch">
      <label><input type="radio" name="mode" value="001"{' checked' if values['mode'] == '001' else ''}> <strong>001</strong> A/B/C/D 的相等关系</label>
      <label><input type="radio" name="mode" value="002"{' checked' if values['mode'] == '002' else ''}> <strong>002</strong> 一类字的特征比例</label>
      <label><input type="radio" name="mode" value="003"{' checked' if values['mode'] == '003' else ''}> <strong>003</strong> 表达式检索</label>
    </div>

    <div id="panel-001" class="panel{' hidden' if values['mode'] != '001' else ''}">
      <div class="grid">
        <label class="field"><span>A 组（字或字类）</span><input type="text" name="group_a" value="{html.escape(values['group_a'])}"></label>
        <label class="field"><span>B 组</span><input type="text" name="group_b" value="{html.escape(values['group_b'])}"></label>
        <label class="field"><span>C 组</span><input type="text" name="group_c" value="{html.escape(values['group_c'])}"></label>
        <label class="field"><span>D 组（可留空，三组比较）</span><input type="text" name="group_d" value="{html.escape(values['group_d'])}"></label>
      </div>
      <div class="grid" style="margin-top:12px">
        <label class="field"><span>比较字段</span><input type="text" name="fields" value="{html.escape(values['fields'])}" placeholder="initial,final,tone"></label>
        <label class="field"><span>多字组档案</span><select name="profile">{option('union', values['profile'], 'union（并集）')}{option('intersection', values['profile'], 'intersection（交集）')}</select></label>
      </div>
      <label class="field" style="margin-top:12px"><span>颜色赋值（可留空）</span><input type="text" name="color_map" value="{html.escape(values['color_map'])}" placeholder="AB|C=#d62728,AC|B=#ff7f0e"><span class="muted">按精确分区赋值，例如 AB|C；不填则使用默认调色板。</span></label>
      <p class="muted">组内多个字用逗号、顿号或空格分隔；以 @ 开头可读取 UTF-8 文件。</p>
    </div>

    <div id="panel-002" class="panel{' hidden' if values['mode'] != '002' else ''}">
      <div class="grid">
        <label class="field"><span>字类</span><textarea name="characters">{html.escape(values['characters'])}</textarea></label>
        <label class="field"><span>特征表达式</span><input type="text" name="feature" value="{html.escape(values['feature'])}" placeholder="S=三 或 tone_category=陰平"><span class="muted">支持 = / ~= / !=；=字 表示与这个字的声/韵/调相同</span></label>
      </div>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>计数单位</span><select name="unit">{option('character', values['unit'], 'character（按字）')}{option('reading', values['unit'], 'reading（按读音）')}</select></label>
        <label class="field"><span>多音字</span><select name="polyphone">{option('all', values['polyphone'], '一致：所有读音都要相符')}{option('any', values['polyphone'], '不一致：一个读音相符即可')}{option('half', values['polyphone'], '算一半：部分相符记 0.5')}</select></label>
        <label class="field"><span>阈值</span><input type="text" name="threshold" value="{html.escape(values['threshold'])}" placeholder="0.5"></label>
        <label class="field"><span>连续插值</span><select name="interpolate">{option('none', values['interpolate'], '不插值（离散点）')}{option('idw', values['interpolate'], 'IDW（推荐，稳健）')}{option('linear', values['interpolate'], 'linear（三角线性）')}{option('cubic', values['interpolate'], 'cubic（三角三次）')}</select></label>
      </div>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>网格大小</span><input type="number" name="grid_size" value="{html.escape(values['grid_size'])}" min="20"></label>
        <label class="field"><span>IDW 半径（度）</span><input type="number" step="0.1" name="interpolate_radius" value="{html.escape(values['interpolate_radius'])}" min="0.1"></label>
        <div>
          {checkbox('bw', values['bw'], '黑白模式（0 纯白，100% 纯黑）')}
          {checkbox('contour', values['contour'], '等高线')}
          {checkbox('clip_boundary', values['clip_boundary'], '按底图裁剪插值面')}
        </div>
      </div>
      <p class="muted">插值只适用于 002 的比例图；IDW 会在远离方言点的区域留空，避免大面积外推。</p>
    </div>

    <div id="panel-003" class="panel{' hidden' if values['mode'] != '003' else ''}">
      <label class="field"><span>表达式</span><textarea name="expression" spellcheck="false">{html.escape(values['expression'])}</textarea></label>
      <p class="muted">
        比较字符的声母（S）、韵母（Y）或声调（D）：<code>S:[三=山 &amp; 三≠闪]</code>；
        每个比较都要在 S:/Y:/D: 作用域内。支持 <code>&amp;</code>、<code>/</code>、<code>|</code>、
        <code>no</code>/<code>!</code>、括号和链式比较
        <code>S:三=山≠闪</code>（等价于 <code>(三=山) &amp; (山≠闪)</code>）。
        <code>{{}}</code> 表示“有一个读音相符即可”，<code>&lt;&gt;</code> 表示“所有读音都要相符”，
        <code>~</code> 表示部分相符；<code>S:三=P</code> 用声母类别，
        <code>S:三 Cm 山</code> 判断同部位。
      </p>
    </div>

    <details open>
      <summary>地图与性能选项</summary>
      <p class="muted">底图为发布版内置的标准中国地图（含台湾、南海诸岛及南海断续线），全国图自动加“南海诸岛”附图；发布版不提供更换底图或去掉附图的选项。</p>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>地图范围 lon0,lon1,lat0,lat1</span><input type="text" name="extent" value="{html.escape(values['extent'])}" placeholder="例如 73,136,17,54"></label>
        <label class="field"><span>方言筛选（pandas query）</span><input type="text" name="dialect_filter" value="{html.escape(values['dialect_filter'])}" placeholder="group == '官话'"></label>
      </div>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>最多方言数</span><input type="number" name="limit" value="{html.escape(values['limit'])}" min="1" placeholder="全部"></label>
        <label class="field"><span>点大小（面积）</span><input type="number" step="1" name="point_size" value="{html.escape(values['point_size'])}" min="0"></label>
        <label class="field"><span>DPI</span><input type="number" name="dpi" value="{html.escape(values['dpi'])}" min="72"></label>
      </div>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>审图号（可选）</span><input type="text" name="map_approval" value="{html.escape(values['map_approval'])}" placeholder="例如 GS(20xx)xxxx号"><span class="muted">正式出版时填写标准地图审图号。</span></label>
      </div>
      <div class="grid three" style="margin-top:12px">
        <label class="field"><span>图宽（英寸）</span><input type="number" step="0.5" name="figsize_w" value="{html.escape(values['figsize_w'])}"></label>
        <label class="field"><span>图高（英寸）</span><input type="number" step="0.5" name="figsize_h" value="{html.escape(values['figsize_h'])}"></label>
        <div>
          {checkbox('label', values['label'], '标注方言名')}
          {checkbox('no_convert', values['no_convert'], '不自动合并简繁')}
        </div>
      </div>
      <p class="muted">底图留空时使用仓库内置的中国底图（data/china_provinces.geojson），已含台湾、南海诸岛与南海断续线；也仍可填入自定义 GeoJSON/shapefile。首次查询需要加载 MCPDict，可能要十几秒。</p>
    </details>

    <div class="actions">
      <button type="submit">运行查询</button>
      <span class="muted">结果写入 output/web/&lt;job&gt;/</span>
    </div>
  </form>

  {result_html}
</main>
<script>
  const modes = document.querySelectorAll('input[name="mode"]');
  const panel1 = document.getElementById('panel-001');
  const panel2 = document.getElementById('panel-002');
  const panel3 = document.getElementById('panel-003');
  function syncMode() {{
    const value = document.querySelector('input[name="mode"]:checked').value;
    panel1.classList.toggle('hidden', value !== '001');
    panel2.classList.toggle('hidden', value !== '002');
    panel3.classList.toggle('hidden', value !== '003');
  }}
  modes.forEach(mode => mode.addEventListener('change', syncMode));
  syncMode();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    """Serve the form, query endpoint and generated files."""

    server_version = "MCPDictConditionUI/1.0"

    def send_html(self, content, status=200):
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_text(self, content, status=200, content_type="text/plain; charset=utf-8"):
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in {"/", "/index.html"}:
            self.send_html(render_page())
        elif self.path == "/health":
            self.send_text("ok")
        elif self.path.startswith("/files/"):
            self.send_file(self.path[len("/files/") :])
        else:
            self.send_text("not found", 404)

    def do_POST(self):
        if self.path != "/query":
            self.send_text("not found", 404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            self.send_text("request too large", 413)
            return
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        form = {
            key: values[-1]
            for key, values in parse_qs(body, keep_blank_values=True).items()
        }

        try:
            outcome = run_query(form)
        except Exception as error:
            self.send_html(render_page(form=form, error=str(error)), 400)
            return

        self.send_html(render_page(form=form, outcome=outcome))

    def send_file(self, name):
        parts = name.split("/")
        if len(parts) != 2:
            self.send_text("not found", 404)
            return
        job, filename = parts
        if not JOB_PATTERN.fullmatch(job) or filename not in FILE_NAMES:
            self.send_text("not found", 404)
            return

        path = os.path.abspath(os.path.join(OUTPUT_ROOT, job, filename))
        root = os.path.abspath(OUTPUT_ROOT)
        if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
            self.send_text("not found", 404)
            return

        content_type = {
            "map.png": "image/png",
            "result.csv": "text/csv; charset=utf-8",
            "summary.txt": "text/plain; charset=utf-8",
        }[filename]
        with open(path, "rb") as file:
            content = file.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format, *args):
        sys.stdout.write(
            "%s - - [%s] %s\n"
            % (self.address_string(), self.log_date_time_string(), format % args)
        )


def build_parser():
    """Build the server command line parser."""

    parser = argparse.ArgumentParser(
        description="Local web UI for MCPDict dialect condition queries.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address")
    parser.add_argument("--port", type=int, default=8765, help="bind port")
    parser.add_argument(
        "--output-root",
        default=os.path.join("output", "web"),
        help="directory for query outputs (default: output/web)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="open the page in the default browser after starting",
    )
    return parser


def main(argv=None):
    """Start the local web server."""

    global BACKEND, OUTPUT_ROOT

    args = build_parser().parse_args(argv)
    BACKEND = load_backend()
    OUTPUT_ROOT = os.path.abspath(args.output_root)
    os.makedirs(OUTPUT_ROOT, exist_ok=True)

    server = HTTPServer((args.host, args.port), Handler)
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    print(f"MCPDict web UI: {url}")
    print("按 Ctrl+C 停止。只读本地 MCPDict 缓存，不下载其他数据。")
    if args.open:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
