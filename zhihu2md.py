#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把知乎下载的 HTML 文章转换成站点用的 Markdown。

用法示例：
    python zhihu2md.py                         # 转换当前目录下的知乎 HTML
    python zhihu2md.py "文章.html"             # 转换指定文件
    python zhihu2md.py --tags "晋语,方言分区"  # 指定 frontmatter 标签
    python zhihu2md.py --delete-source         # 转换成功后删除源 HTML 和 _files 目录
    python zhihu2md.py --build                 # 转换后运行 node build.js

只提取文章正文（div.RichText.Post-RichText），页面上的作者卡片、
版权块、站点导航和页脚不会写入 Markdown。
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup, NavigableString, Tag

SHANGHAI_TZ = timezone(timedelta(hours=8))
INVALID_FILENAME_CHARS = r'<>:"/\|?*'


def sanitize_filename(name: str, fallback: str = "未命名文章") -> str:
    name = re.sub(r"[\x00-\x1f]", "", name)
    name = re.sub(f"[{re.escape(INVALID_FILENAME_CHARS)}]", "_", name)
    name = name.strip().rstrip(".")
    return name or fallback


def parse_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    tags = []
    for part in re.split(r"[,，]", raw):
        tag = part.strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def find_html_inputs(inputs: list[str]) -> list[str]:
    if not inputs:
        inputs = ["."]
    candidates: list[str] = []
    for item in inputs:
        if os.path.isdir(item):
            # 只看目录第一层，避免把 posts/ 等生成结果当成输入
            for path in sorted(glob.glob(os.path.join(item, "*.html"))):
                candidates.append(path)
        else:
            candidates.append(item)

    result = []
    seen = set()
    for path in candidates:
        abspath = os.path.abspath(path)
        if abspath in seen:
            continue
        seen.add(abspath)
        if not os.path.isfile(path):
            print(f"[跳过] 文件不存在：{path}", file=sys.stderr)
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                head = fh.read(400_000)
        except OSError as exc:
            print(f"[跳过] 无法读取 {path}：{exc}", file=sys.stderr)
            continue
        if "Post-RichText" in head or "Post-Title" in head:
            result.append(path)
        elif inputs != ["."]:
            print(f"[跳过] 不是知乎文章页面：{path}", file=sys.stderr)
    return result


# ---------------------------------------------------------------------------
# HTML -> Markdown
# ---------------------------------------------------------------------------


def image_name(src: str) -> str:
    return os.path.basename(src.replace("\\", "/"))


def inline(node, img_map: dict[str, str]) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""

    name = node.name
    if name == "svg":
        return ""
    if name == "br":
        return "  \n"
    if name == "img":
        src = node.get("src") or ""
        alt = (node.get("alt") or "").strip()
        target = img_map.get(image_name(src))
        if target:
            return f"![{alt}](./{target})"
        return ""

    inner = "".join(inline(child, img_map) for child in node.children)
    if name in ("strong", "b"):
        return f"**{inner}**"
    if name in ("em", "i"):
        return f"*{inner}*"
    if name == "code":
        return f"`{inner}`"
    # 知乎正文里的链接（作者/实体词链接）只保留文字，去掉 URL 和追踪参数
    if name == "a":
        return inner
    return inner


def convert_list(node, img_map: dict[str, str], ordered: bool = False) -> str:
    lines: list[str] = []
    index = 1
    for child in node.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "li":
            inline_parts: list[str] = []
            nested: list[str] = []
            for part in child.children:
                if isinstance(part, Tag) and part.name in ("ul", "ol"):
                    nested.append(convert_list(part, img_map, ordered=(part.name == "ol")))
                else:
                    inline_parts.append(inline(part, img_map))
            text = "".join(inline_parts).strip()
            text = re.sub(r"  \n", "\n", text)
            marker = f"{index}. " if ordered else "- "
            sublines = text.split("\n") if text else [""]
            item = marker + sublines[0]
            for extra in sublines[1:]:
                item += "\n   " + extra
            for nested_list in nested:
                item += "\n" + "\n".join("  " + line for line in nested_list.split("\n"))
            lines.append(item)
            index += 1
        elif child.name in ("ul", "ol"):
            lines.append(convert_list(child, img_map, ordered=(child.name == "ol")))
        elif child.name == "br":
            continue
    return "\n".join(lines)


def convert_table(table, img_map: dict[str, str]) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells: list[str] = []
        for cell in tr.find_all(["th", "td"], recursive=False):
            text = re.sub(r"\s+", " ", inline(cell, img_map)).strip()
            cells.append(text.replace("|", "\\|"))
        if cells:
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in rows[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def convert_block(node, img_map: dict[str, str]) -> str:
    if isinstance(node, NavigableString):
        return str(node).strip()
    if not isinstance(node, Tag):
        return ""

    name = node.name
    if name == "svg":
        return ""
    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(name[1])
        return "#" * level + " " + inline(node, img_map).strip()
    if name == "p":
        return inline(node, img_map).strip()
    if name == "figure":
        image = node.find("img")
        caption = node.find("figcaption")
        caption_text = inline(caption, img_map).strip() if caption else ""
        alt = ""
        if image:
            alt = (image.get("alt") or "").strip()
        if not alt:
            alt = caption_text
        parts: list[str] = []
        if image:
            src = image.get("src") or ""
            target = img_map.get(image_name(src))
            if target:
                parts.append(f"![{alt}](./{target})")
        if caption_text:
            parts.append(f"*{caption_text}*")
        return "\n\n".join(parts)
    if name == "blockquote":
        inner = convert_children(node, img_map)
        return "\n".join(("> " + line).rstrip() if line.strip() else ">" for line in inner.split("\n"))
    if name in ("ul", "ol"):
        return convert_list(node, img_map, ordered=(name == "ol"))
    if name == "table":
        return convert_table(node, img_map)
    if name in ("div", "section", "article"):
        return convert_children(node, img_map)
    if name == "hr":
        return "---"
    return inline(node, img_map).strip()


def convert_children(node, img_map: dict[str, str]) -> str:
    blocks: list[str] = []
    block_tags = {
        "p", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
        "figure", "blockquote", "table", "div", "section", "article", "hr",
    }
    for child in node.children:
        if isinstance(child, NavigableString):
            text = str(child).strip()
            if text:
                blocks.append(text)
        elif isinstance(child, Tag):
            if child.name in block_tags:
                blocks.append(convert_block(child, img_map))
            elif child.name == "br":
                continue
            else:
                text = inline(child, img_map).strip()
                if text:
                    blocks.append(text)
    return "\n\n".join(block for block in blocks if block.strip())


# ---------------------------------------------------------------------------
# 图片处理
# ---------------------------------------------------------------------------


def copy_images(body, html_path: str, title: str, output_dir: str) -> dict[str, str]:
    img_map: dict[str, str] = {}
    index = 0
    base_dir = os.path.dirname(os.path.abspath(html_path))
    for image in body.find_all("img"):
        src = (image.get("src") or "").strip()
        if not src:
            continue
        base = image_name(src)
        if not base:
            continue
        local_path = os.path.normpath(os.path.join(base_dir, src.replace("./", "")))
        index += 1
        if os.path.isfile(local_path):
            ext = os.path.splitext(base)[1].lower() or ".jpg"
            new_name = f"{title}-图片{index}{ext}"
            dest = os.path.join(output_dir, new_name)
            shutil.copy2(local_path, dest)
            img_map[base] = new_name
        elif re.match(r"^https?://", src):
            # 本地没下载到图片时，保留原始网络地址
            img_map[base] = src
        else:
            print(f"[警告] 找不到图片：{local_path}", file=sys.stderr)
    return img_map


# ---------------------------------------------------------------------------
# 单篇转换
# ---------------------------------------------------------------------------


def get_publish_date(soup, html_path: str) -> str:
    meta = soup.find("meta", attrs={"itemprop": "datePublished"})
    if meta and meta.get("content"):
        raw = meta["content"].strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return datetime.fromtimestamp(os.path.getmtime(html_path)).strftime("%Y-%m-%d")


def convert_file(html_path: str, args, tags: list[str]) -> int:
    with open(html_path, "r", encoding="utf-8", errors="ignore") as fh:
        soup = BeautifulSoup(fh.read(), "lxml")

    title_tag = soup.find("h1", class_="Post-Title")
    title = title_tag.get_text(strip=True) if title_tag else os.path.splitext(os.path.basename(html_path))[0]
    safe_title = sanitize_filename(title)

    body = soup.find("div", class_=lambda c: c and "Post-RichText" in c)
    if body is None:
        body = soup.find("div", class_="RichText")
    if body is None:
        print(f"[跳过] 找不到文章正文：{html_path}", file=sys.stderr)
        return 1

    output_dir = args.out
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, safe_title + ".md")
    if os.path.exists(output_path) and not args.force:
        print(f"[跳过] 目标已存在：{output_path}（加 --force 覆盖）")
        return 0

    # 移除图标和链接（保留链接文字）
    for svg in body.find_all("svg"):
        svg.decompose()
    for link in body.find_all("a"):
        link.unwrap()

    img_map = copy_images(body, html_path, safe_title, output_dir)
    markdown = convert_children(body, img_map)
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()

    frontmatter = [f"date: {get_publish_date(soup, html_path)}"]
    if tags:
        frontmatter.append(f"tags: [{', '.join(tags)}]")

    # 正文里如果已经有同名 H1，就不重复添加
    body_has_title_h1 = bool(re.match(r"^#\s+" + re.escape(title) + r"\s*$", markdown.split("\n", 1)[0]))
    content = "---\n" + "\n".join(frontmatter) + "\n---\n\n"
    if not body_has_title_h1:
        content += f"# {title}\n\n"
    content += markdown + "\n"

    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(content)
    print(f"[完成] {title} -> {output_path}")

    if args.delete_source:
        delete_source_files(html_path)
    return 0


def force_remove(path: str) -> None:
    if not os.path.exists(path):
        return
    if os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            for name in files + dirs:
                try:
                    os.chmod(os.path.join(root, name), stat.S_IWRITE)
                except OSError:
                    pass
        shutil.rmtree(path)
    else:
        try:
            os.chmod(path, stat.S_IWRITE)
        except OSError:
            pass
        os.remove(path)


def delete_source_files(html_path: str) -> None:
    stem = os.path.splitext(html_path)[0]
    assets = stem + "_files"
    for target in (html_path, assets):
        try:
            force_remove(target)
            print(f"[已删除源文件] {target}")
        except OSError as exc:
            print(f"[警告] 无法删除 {target}：{exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="把知乎下载的 HTML 文章转换成 content/posts 下的 Markdown。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("inputs", nargs="*", help="知乎 HTML 文件或目录（默认：当前目录）")
    parser.add_argument("-o", "--out", default=os.path.join("content", "posts"), help="Markdown 输出目录")
    parser.add_argument("-t", "--tags", help="frontmatter 标签，逗号分隔")
    parser.add_argument("-f", "--force", action="store_true", help="目标 Markdown 已存在时覆盖")
    parser.add_argument("--delete-source", action="store_true", help="转换成功后删除源 HTML 及其 _files 目录")
    parser.add_argument("--build", action="store_true", help="转换完成后运行 node build.js")
    args = parser.parse_args()

    inputs = find_html_inputs(args.inputs)
    if not inputs:
        print("没有找到知乎文章 HTML。", file=sys.stderr)
        return 1

    tags = parse_tags(args.tags)
    failed = 0
    for html_path in inputs:
        try:
            failed += convert_file(html_path, args, tags)
        except Exception as exc:  # 单篇失败不影响其他文章
            print(f"[失败] {html_path}：{exc}", file=sys.stderr)
            failed += 1

    if args.build and failed == 0:
        print("[构建] node build.js")
        subprocess.run(["node", "build.js"], check=False)

    if failed:
        print(f"\n有 {failed} 篇文章处理失败。", file=sys.stderr)
        return 1
    print(f"\n共处理 {len(inputs)} 篇文章。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
