#!/usr/bin/env node
/**
 * 本站 · 迷你静态站点生成器（零依赖）
 * 用法：node build.js
 *
 * 只需要 Node.js，不需要 npm install。
 * 它做的事情：
 *   1. 读取 content/posts/*.md
 *   2. 把 Markdown 转成 HTML
 *   3. 套上 90 年代风格的手绘模板
 *   4. 输出到 posts/*.html、index.html、archive.html、about.html、404.html
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const CONTENT_DIR = path.join(ROOT, 'content');
const POSTS_SRC = path.join(CONTENT_DIR, 'posts');
const POSTS_OUT = path.join(ROOT, 'posts');

const SITE = {
  name: '{被迫隐去名字}的笔记记录。',
  tagline: "Sisirapuspa Notebook",
  marquee: '☁ 欢迎来阅读{被迫隐去名字}的笔记 ✿ 留言请issue ✿ 本站最佳浏览分辨率 800×600 ☁',
};

/* ------------------------------ 小工具 ------------------------------ */

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtDate(date) {
  return String(date || '').replace(/-/g, '.');
}

function shorten(s, n) {
  s = String(s);
  return s.length > n ? s.slice(0, n) + '…' : s;
}

function pad2(n) {
  return String(n).padStart(2, '0');
}

function formatLocalDate(d) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

// 生成安全的文章文件名/URL 片段：去掉 Markdown 标题标记和 Windows/URL 保留字符。
function postSlug(raw) {
  const slug = String(raw)
    .trim()
    .replace(/^#+\s*/, '')
    .replace(/[\\/:*?"<>|#%]+/g, '-')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-+|-+$/g, '')
    .replace(/\.+$/g, '');
  return slug || 'post';
}

// 链接里对 slug 做 URL 编码，避免 #、空格等字符被浏览器当成锚点或截断路径。
function postHref(slug, prefix = '') {
  return `${prefix}posts/${encodeURIComponent(slug)}.html`;
}

/* ---------------------------- 读取 Markdown --------------------------- */

function parseFrontmatter(raw) {
  const m = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  if (!m) return { data: {}, body: raw };
  const data = {};
  m[1].split(/\r?\n/).forEach((line) => {
    const idx = line.indexOf(':');
    if (idx === -1) return;
    const key = line.slice(0, idx).trim();
    let val = line.slice(idx + 1).trim();
    if (/^\[.*\]$/.test(val)) {
      val = val
        .slice(1, -1)
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
    } else if (
      (val.startsWith('"') && val.endsWith('"')) ||
      (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    data[key] = val;
  });
  return { data, body: raw.slice(m[0].length) };
}

function makeExcerpt(body) {
  const plain = extractDefinitions(String(body)).body
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*>\s?/gm, '')
    .replace(/\[\^[^\]]+\]/g, '')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\[[^\]]*\]/g, '$1')
    .replace(/[*_`#>~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return plain.length > 100 ? plain.slice(0, 100) + '…' : plain;
}

function loadPage(file) {
  const raw = fs.readFileSync(path.join(CONTENT_DIR, file), 'utf8');
  const { data, body } = parseFrontmatter(raw);
  return { title: data.title || '', body };
}

function loadPosts() {
  const files = fs
    .readdirSync(POSTS_SRC)
    .filter((f) => f.endsWith('.md'));
  const usedSlugs = new Set();
  const posts = files.map((file) => {
      const filePath = path.join(POSTS_SRC, file);
      const raw = fs.readFileSync(filePath, 'utf8');
      const { data, body } = parseFrontmatter(raw);
      const rawSlug = data.slug || file.replace(/\.md$/, '');
      const baseSlug = postSlug(rawSlug);
      let slug = baseSlug;
      let n = 2;
      while (usedSlugs.has(slug.toLowerCase())) {
        slug = `${baseSlug}-${n}`;
        n++;
      }
      usedSlugs.add(slug.toLowerCase());

      // 没有 frontmatter 的文章：若第一行就是 "# 标题"，拿它当标题并去掉重复的 H1；
      // 否则沿用文件名当标题（同音字表这类文章开头是普通文字，不能误取后面的 "# 韵母"）。
      let title = data.title || '';
      let postBody = body;
      const trimmed = body.replace(/^\s+/, '');
      if (!title) {
        const h1 = trimmed.match(/^#\s+([^\n]+)/);
        if (h1) {
          title = h1[1].trim();
          postBody = trimmed.slice(h1[0].length).replace(/^\s+/, '');
        }
      }

      const stat = fs.statSync(filePath);
      return {
        slug,
        title: title || baseSlug,
        date: data.date || formatLocalDate(stat.mtime),
        tags: Array.isArray(data.tags) ? data.tags : data.tags ? [data.tags] : [],
        mood: data.mood || '',
        excerpt: data.excerpt || makeExcerpt(postBody),
        body: postBody,
      };
    });
  return posts.sort((a, b) => String(b.date).localeCompare(String(a.date)));
}

/* ----------------------------- Markdown ------------------------------ */

function createRenderContext() {
  return {
    footnotes: new Map(),
    linkDefs: new Map(),
    usedFootnotes: [],
    footnoteById: new Map(),
    footnoteCount: 0,
    footnoteStack: [],
  };
}

function extractDefinitions(md) {
  const lines = String(md).replace(/\r\n?/g, '\n').split('\n');
  const body = [];
  const footnotes = new Map();
  const linkDefs = new Map();
  let inFence = false;
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (/^\s{0,3}```/.test(line)) {
      inFence = !inFence;
      body.push(line);
      i++;
      continue;
    }

    if (!inFence) {
      // 脚注定义：[^id]: 内容，支持缩进的续行
      const fn = line.match(/^ {0,3}\[\^([^\]]+)\]:[ \t]*(.*)$/);
      if (fn) {
        const id = fn[1].trim().toLowerCase();
        const content = [fn[2]];
        i++;
        while (i < lines.length) {
          const next = lines[i];
          if (/^( {2,}|\t)/.test(next)) {
            content.push(next.replace(/^( {2,}|\t)/, ''));
            i++;
          } else if (!next.trim()) {
            let j = i + 1;
            while (j < lines.length && !lines[j].trim()) j++;
            if (j < lines.length && /^( {2,}|\t)/.test(lines[j])) {
              content.push('');
              i++;
            } else {
              break;
            }
          } else {
            break;
          }
        }
        footnotes.set(id, content.join('\n').trim());
        continue;
      }

      // 引用式链接定义：[id]: url "title"
      const ref = line.match(
        /^ {0,3}\[([^\]]+)\]:[ \t]*(?:<([^>]+)>|(\S+))(?:[ \t]+(?:"([^"]*)"|'([^']*)'|\(([^)]*)\)))?[ \t]*$/
      );
      if (ref && !ref[1].trim().startsWith('^')) {
        linkDefs.set(ref[1].trim().toLowerCase(), {
          url: ref[2] || ref[3],
          title: ref[4] || ref[5] || ref[6] || '',
        });
        i++;
        continue;
      }
    }

    body.push(line);
    i++;
  }

  return { body: body.join('\n'), footnotes, linkDefs };
}

function linkHtml(labelHtml, url, title) {
  const href = escapeHtml(url);
  const titleAttr = title ? ` title="${escapeHtml(title)}"` : '';
  const external = /^(?:https?:)?\/\//i.test(url)
    ? ' target="_blank" rel="noopener noreferrer"'
    : '';
  return `<a href="${href}"${titleAttr}${external}>${labelHtml}</a>`;
}

function footnoteRef(id, ctx) {
  const key = String(id).trim().toLowerCase();
  if (!ctx.footnotes.has(key)) return null;
  if (ctx.footnoteStack.includes(key)) return null;

  let info = ctx.footnoteById.get(key);
  if (!info) {
    ctx.footnoteCount += 1;
    info = {
      id: key,
      number: ctx.footnoteCount,
      content: ctx.footnotes.get(key),
      refs: [],
    };
    ctx.footnoteById.set(key, info);
    ctx.usedFootnotes.push(info);
  }

  info.refs.push(info.refs.length + 1);
  const refNumber = info.refs.length;
  const refId =
    refNumber === 1 ? `fnref-${info.number}` : `fnref-${info.number}-${refNumber}`;
  return `<sup class="footnote-ref" id="${refId}"><a href="#fn-${info.number}" role="doc-noteref" aria-label="脚注 ${info.number}">[${info.number}]</a></sup>`;
}

function renderFootnotes(ctx) {
  const items = [];
  let index = 0;

  while (index < ctx.usedFootnotes.length) {
    const info = ctx.usedFootnotes[index];
    index += 1;

    ctx.footnoteStack.push(info.id);
    let contentHtml = renderBlocks(info.content, ctx);
    ctx.footnoteStack.pop();

    if (
      /^<p>[\s\S]*<\/p>$/.test(contentHtml) &&
      (contentHtml.match(/<p>/g) || []).length === 1
    ) {
      contentHtml = contentHtml.slice(3, -4);
    }

    const backrefs = info.refs
      .map((n) => {
        const refId =
          n === 1 ? `fnref-${info.number}` : `fnref-${info.number}-${n}`;
        return `<a class="footnote-backref" href="#${refId}" aria-label="返回正文">↩</a>`;
      })
      .join(' ');

    items.push(
      `<li id="fn-${info.number}">${contentHtml}${
        contentHtml ? ' ' : ''
      }${backrefs}</li>`
    );
  }

  return `\n<section class="footnotes" aria-label="脚注">\n<ol>\n${items.join(
    '\n'
  )}\n</ol>\n</section>`;
}

function renderInline(text, ctx) {
  if (!ctx) ctx = createRenderContext();
  const keep = [];
  const stash = (html) => {
    keep.push(html);
    return `@@KEEP${keep.length - 1}@@`;
  };

  let s = String(text);

  // 行内代码：先保护起来，避免里面的 * _ < 被当成 Markdown/HTML
  s = s.replace(/`([^`]+)`/g, (_, c) => stash(`<code>${escapeHtml(c)}</code>`));

  // Markdown 自动链接：<https://example.com> / <mailto:a@b.com>
  s = s.replace(/<((?:https?:\/\/|mailto:)[^\s<>]+)>/gi, (_, url) => {
    const display = url.replace(/^mailto:/i, '');
    return stash(linkHtml(escapeHtml(display), url, ''));
  });

  // 允许正文里直接写行内 HTML（如 <sub>、<sup>、<br>），只保留标签本身
  s = s.replace(/<\/?[a-zA-Z][a-zA-Z0-9-]*(?:\s[^<>]*?)?\/?>/g, (tag) => stash(tag));

  // 脚注引用：[^id]
  s = s.replace(/\[\^([^\]\n]+)\]/g, (m, id) => {
    const html = footnoteRef(id, ctx);
    return html ? stash(html) : m;
  });

  // 图片：![alt](url "title")
  s = s.replace(
    /!\[([^\]]*)\]\(\s*((?:[^()\s]|\([^()\s]*\))+)(?:\s+["']([^"']*)["'])?\s*\)/g,
    (_, alt, url, title) =>
      stash(
        `<img src="${escapeHtml(url)}" alt="${escapeHtml(
          alt
        )}" loading="lazy"${
          title ? ` title="${escapeHtml(title)}"` : ''
        }>`
      )
  );

  // 行内链接：[文字](url "title")
  s = s.replace(
    /\[([^\]]+)\]\(\s*((?:[^()\s]|\([^()\s]*\))+)(?:\s+["']([^"']*)["'])?\s*\)/g,
    (_, label, url, title) =>
      stash(linkHtml(renderInline(label, ctx), url, title || ''))
  );

  // 引用式链接：[文字][id] 或 [文字][]
  s = s.replace(/\[([^\]\n]+)\]\[([^\]\n]*)\]/g, (m, label, refId) => {
    const def = ctx.linkDefs.get(String(refId || label).trim().toLowerCase());
    if (!def) return m;
    return stash(linkHtml(renderInline(label, ctx), def.url, def.title));
  });

  // 简写引用式链接：[id]
  s = s.replace(/\[([^\]\n]+)\](?![(\[])/g, (m, refId) => {
    const def = ctx.linkDefs.get(String(refId).trim().toLowerCase());
    if (!def) return m;
    return stash(linkHtml(renderInline(refId, ctx), def.url, def.title));
  });

  // 裸链接：https://... 或 www....
  s = s.replace(
    /(^|[\s(（【「>])((?:https?:\/\/|www\.)[^\s<)\]}>）】」，。；：！？、]+)/g,
    (m, pre, rawUrl) => {
      let url = rawUrl;
      let trail = '';
      while (/[.,;:!?，。；：！？、]$/.test(url)) {
        trail = url.slice(-1) + trail;
        url = url.slice(0, -1);
      }
      if (!url) return m;
      const href = /^www\./i.test(url) ? `https://${url}` : url;
      return `${pre}${stash(linkHtml(escapeHtml(url), href, ''))}${trail}`;
    }
  );

  s = escapeHtml(s);

  // 只强调真正包裹文字的部分；像 *ɑŋ | *aŋ 这种音标星号保持原样
  s = s.replace(/\*\*([^*\n]+?)\*\*/g, (m, c) =>
    /^\s|\s$/.test(c) ? m : `<strong>${c}</strong>`
  );
  s = s.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
  s = s.replace(
    /(^|[\s(\[（【，。；：、>])\*(?![\s*])([^*\n]*?[^\s*])\*(?=$|[\s)\]}\）】，。；：、！？!?.,;:>])/g,
    (m, pre, c) => `${pre}<em>${c}</em>`
  );

  s = s.replace(/@@KEEP(\d+)@@/g, (_, i) => keep[Number(i)]);

  return s;
}

function splitTableRow(line) {
  let s = String(line).trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|')) s = s.slice(0, -1);
  return s.split('|').map((c) => c.trim());
}

function isTableDelimiter(line) {
  if (!line || !line.includes('-')) return false;
  const cells = splitTableRow(line);
  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

function isTableStart(lines, i) {
  if (i + 1 >= lines.length) return false;
  const head = lines[i];
  if (!head || !head.includes('|')) return false;
  if (!isTableDelimiter(lines[i + 1])) return false;
  return splitTableRow(head).length === splitTableRow(lines[i + 1]).length;
}

function isBlockStart(lines, i) {
  const line = lines[i];
  return (
    /^\s{0,3}```/.test(line) ||
    /^\s{0,3}#{1,6}\s+/.test(line) ||
    /^\s*>\s?/.test(line) ||
    /^\s{0,3}[-*+]\s+/.test(line) ||
    /^\s{0,3}\d+\.\s+/.test(line) ||
    /^\s*([-*_])(\s*\1){2,}\s*$/.test(line) ||
    isTableStart(lines, i)
  );
}

function renderBlocks(md, ctx = createRenderContext()) {
  const lines = String(md).replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  let i = 0;
  const blank = (l) => !l || !l.trim();

  while (i < lines.length) {
    const line = lines[i];

    if (blank(line)) {
      i++;
      continue;
    }

    /* 代码块 */
    const fence = line.match(/^\s{0,3}```\s*([\w-]*)\s*$/);
    if (fence) {
      i++;
      const lang = fence[1] || '';
      const buf = [];
      while (i < lines.length && !/^\s{0,3}```\s*$/.test(lines[i])) {
        buf.push(lines[i]);
        i++;
      }
      i++;
      if (lang.toLowerCase() === 'mermaid') {
        out.push(`<div class="mermaid">\n${escapeHtml(buf.join('\n'))}\n</div>`);
      } else {
        out.push(
          `<pre><code${lang ? ` class="language-${lang}"` : ''}>${escapeHtml(
            buf.join('\n')
          )}</code></pre>`
        );
      }
      continue;
    }

    /* 标题 */
    const h = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/);
    if (h) {
      const level = h[1].length;
      out.push(`<h${level}>${renderInline(h[2].trim(), ctx)}</h${level}>`);
      i++;
      continue;
    }

    /* 分割线 */
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      out.push('<hr>');
      i++;
      continue;
    }

    /* 表格（GFM 管道表格） */
    if (isTableStart(lines, i)) {
      const header = splitTableRow(lines[i]);
      const dividers = splitTableRow(lines[i + 1]);
      const aligns = dividers.map((c) => {
        if (c.startsWith(':') && c.endsWith(':')) return 'center';
        if (c.endsWith(':')) return 'right';
        if (c.startsWith(':')) return 'left';
        return '';
      });
      i += 2;

      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        rows.push(splitTableRow(lines[i]));
        i++;
      }

      const alignAttr = (idx) =>
        aligns[idx] ? ` style="text-align:${aligns[idx]}"` : '';
      const headHtml = header
        .map((c, idx) => `<th${alignAttr(idx)}>${renderInline(c, ctx)}</th>`)
        .join('');
      const bodyHtml = rows
        .map(
          (row) =>
            `<tr>${row
              .map((c, idx) => `<td${alignAttr(idx)}>${renderInline(c, ctx)}</td>`)
              .join('')}</tr>`
        )
        .join('');

      out.push(
        `<div class="table-wrap"><table><thead><tr>${headHtml}</tr></thead>${
          bodyHtml ? `<tbody>${bodyHtml}</tbody>` : ''
        }</table></div>`
      );
      continue;
    }

    /* 引用 */
    if (/^\s*>\s?/.test(line)) {
      const buf = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        buf.push(lines[i].replace(/^\s*>\s?/, ''));
        i++;
      }
      out.push(`<blockquote>${renderBlocks(buf.join('\n'), ctx)}</blockquote>`);
      continue;
    }

    /* 无序列表 */
    if (/^\s{0,3}[-*+]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s{0,3}[-*+]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s{0,3}[-*+]\s+/, ''));
        i++;
      }
      out.push(
        `<ul>${items.map((t) => `<li>${renderInline(t, ctx)}</li>`).join('')}</ul>`
      );
      continue;
    }

    /* 有序列表 */
    if (/^\s{0,3}\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s{0,3}\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s{0,3}\d+\.\s+/, ''));
        i++;
      }
      out.push(
        `<ol>${items.map((t) => `<li>${renderInline(t, ctx)}</li>`).join('')}</ol>`
      );
      continue;
    }

    /* 普通段落 */
    const buf = [];
    while (i < lines.length && !blank(lines[i]) && !isBlockStart(lines, i)) {
      buf.push(lines[i]);
      i++;
    }
    if (buf.length === 0) {
      buf.push(lines[i]);
      i++;
    }
    const html = renderInline(buf.join('\n'), ctx).replace(/\n/g, '<br>');
    out.push(`<p>${html}</p>`);
  }

  return out.join('\n');
}

function renderMarkdown(md) {
  const ctx = createRenderContext();
  const { body, footnotes, linkDefs } = extractDefinitions(md);
  ctx.footnotes = footnotes;
  ctx.linkDefs = linkDefs;
  let html = renderBlocks(body, ctx);
  if (ctx.usedFootnotes.length) html += renderFootnotes(ctx);
  return html;
}

/* ------------------------------ 模板零件 ------------------------------ */

function navItem(prefix, active, key, href, label) {
  return `<a class="nav-btn${active === key ? ' is-active' : ''}" href="${prefix}${href}">${label}</a>`;
}

function header(prefix, active) {
  return `
  <header class="site-header">
    <span class="tape tape-left" aria-hidden="true"></span>
    <span class="tape tape-right" aria-hidden="true"></span>
    <img class="corner-flower corner-l" src="${prefix}assets/img/jasmine-flower.svg" alt="" aria-hidden="true">
    <img class="corner-flower corner-r" src="${prefix}assets/img/jasmine-flower.svg" alt="" aria-hidden="true">
    <img class="garland" src="${prefix}assets/img/garland.svg" alt="" aria-hidden="true">
    <h1 class="site-title"><a href="${prefix}index.html">本站</a></h1>
    <p class="site-sub">✿ Jasmine's Little Homepage ✿</p>
  </header>
  <div class="marquee-bar">
    <marquee scrollamount="4" behavior="scroll" direction="left">${escapeHtml(
      SITE.marquee
    )}</marquee>
  </div>
  <nav class="nav" aria-label="主导航">
    ${navItem(prefix, active, 'home', 'index.html', '⌂ 首页')}
    ${navItem(prefix, active, 'archive', 'archive.html', '✎ 文章归档')}
    ${navItem(prefix, active, 'tags', 'tags.html', '❀ 标签')}
    ${navItem(prefix, active, 'about', 'about.html', '❀ 关于我')}
    <a class="nav-btn" href="mailto:jasmine@example.com">✉ 写信给我</a>
    <button type="button" class="nav-btn font-toggle" id="font-toggle" aria-pressed="false" title="切换字体：手写体 / 思源宋体 + Calibri">✎ 调字体</button>
  </nav>`;
}

function sidebar(prefix) {
  return `
  <section class="side-box">
    <h3 class="side-title">{被迫隐去名字}想告诉你的</h3>
    <p>本站于 2026 年 12 月重新开张 ✿<br>谢谢你来阅读。</p>
    <p class="blink">★ NEW! 持续更新中 ★</p>
    <p class="tiny">“人是自己命运的主人！——Kim”</p>
  </section>

  <section class="side-box">
    <h3 class="side-title">访客计数器</h3>
    <p class="counter-label">你乃是第</p>
    <div class="counter" id="visitor-counter" aria-label="访客计数器">
      <span>0</span><span>0</span><span>0</span><span>2</span><span>2</span><span>3</span>
    </div>
    <p class="counter-label">个访问了这个地方的</p>
    <p class="tiny">笑死，数量怕是编造的吧？</p>
  </section>

  <section class="side-box">
    <h3 class="side-title">想说的话</h3>
    <p>不知道。</p>
    <p class="tiny">现在时间：<span id="clock">--:--:--</span></p>
    <p class="tiny">最后更新：2026.12.28</p>
  </section>

  <section class="side-box">
    <h3 class="side-title">友情链接</h3>
    <ul class="link-list">
      <li><a href="https://ruthsame.github.io" target="_blank" rel="noopener">一个人的blog</a></li>
      <li><a href="https://www.markdownguide.org/" target="_blank" rel="noopener">Markdown 指南</a></li>
      <li><a href="${prefix}archive.html">我的文章归档</a></li>
      <li><a href="${prefix}about.html">关于本人</a></li>
    </ul>
    <p class="tiny">欢迎交换链接，想办法告诉我就好。</p>
  </section>

  <section class="side-box">
    <h3 class="side-title">小徽章</h3>
    <div class="badges">
      <span class="badge badge-pink">Best viewed in IE 5.0</span>
      <span class="badge badge-blue">800 × 600</span>
      <span class="badge badge-green">Made with 微软大战准则</span>
      <span class="badge badge-yellow">?!Gharen!?></span>
      <span class="badge badge-dark">NO COOKIES</span>
    </div>
  </section>

  <section class="side-box">
    <h3 class="side-title">留言板</h3>
    <p>想说什么都可以，我会认真读的。</p>

  </section>`;
}

function footer() {
  return `
  <footer class="site-footer">
    <div class="flower-line" aria-hidden="true">✿ ❀ ✿ ❀ ✿</div>
    <div class="webring">
      <span class="webring-label">❀ 唉唉 ❀</span>
      <span class="webring-pill">« 上一站</span>
      <span class="webring-pill">随机逛逛</span>
      <span class="webring-pill">下一站 »</span>
    </div>
    <p class="tiny">（本站还没加入任何联盟，按钮是装样子的，就像我活着也是。）</p>
    <p>© Sisirapuspa/Talvikukka 最佳浏览环境：Windows 98 + IE 5.0 + 800×600</p>
    <p>本站不使用 Cookie、不追踪访客、没有算法推荐，只有{被迫隐去名字}。</p>
  </footer>`;
}

function htmlPage({ title, description, prefix = '', active = '', content }) {
  const pageTitle = title
    ? `${title} · ${SITE.name}`
    : `${SITE.name} · ${SITE.tagline}`;
  const mermaidScript = content.includes('class="mermaid"')
    ? `  <script type="module">
    import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
    mermaid.initialize({
      startOnLoad: true,
      theme: 'base',
      themeVariables: {
        primaryColor: '#fde4ec',
        primaryTextColor: '#3b2a33',
        primaryBorderColor: '#eb507e',
        lineColor: '#c23a63',
        secondaryColor: '#ffe9a8',
        tertiaryColor: '#fffdf7',
        fontFamily: 'KaiTi, STKaiti, serif'
      }
    });
  </script>
`
    : '';
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(pageTitle)}</title>
  <meta name="description" content="${escapeHtml(description || '手绘 90s 风格的个人小站')}">
  <meta name="author" content="Fleur">
  <link rel="icon" href="${prefix}assets/img/favicon.svg" type="image/svg+xml">
  <script>
    (function () {
      var ua = (navigator.userAgent || '').toLowerCase();
      var blockedTokens = [
        'ucbrowser', 'ucweb', 'ubrowser', 'uc browser',
        'quark',
        'baidu', 'baiduboxapp', 'bidubrowser',
        'micromessenger', 'wechat', 'wxwork',
        'qqbrowser', 'mqqbrowser', 'qq/',
        '360se', '360ee', '360browser', 'qihoo',
        'huaweibrowser', 'huawei browser',
        'miuibrowser', 'mibrowser', 'mi browser', 'xiaomibrowser', 'xiaomi browser',
        'sogou', '2345', 'liebao', 'lbbrowser', 'maxthon',
        'vivobrowser', 'vivo browser', 'heytapbrowser', 'oppobrowser', 'oppo browser',
        'honorbrowser', 'honor browser', 'mzbrowser', 'mz browser',
        'lenovobrowser', 'lenovo browser', 'alook', 'xbrowser',
        'alipayclient', 'dingtalk', 'weibo', 'toutiao', 'douyin',
        'bytedancewebview', 'newsarticle', 'aweme'
      ];
      var blocked = false;
      for (var i = 0; i < blockedTokens.length; i++) {
        if (ua.indexOf(blockedTokens[i]) !== -1) {
          blocked = true;
          break;
        }
      }
      if (!blocked) return;
      document.documentElement.style.display = 'none';
      window.stop();
      window.location.replace('about:blank');
    })();
  </script>
  <script>
    (function () {
      try {
        if (localStorage.getItem('jasmine_font') === 'serif') {
          document.documentElement.setAttribute('data-font', 'serif');
        }
      } catch (e) {}
    })();
  </script>
  <link rel="stylesheet" href="${prefix}assets/css/style.css">
  <script src="${prefix}assets/js/retro.js" defer></script>
</head>
<body>
  <div class="page">
    ${header(prefix, active)}
    <div class="layout">
      <main class="main">
${content}
      </main>
      <aside class="sidebar">
${sidebar(prefix)}
      </aside>
    </div>
    ${footer()}
  </div>
${mermaidScript}</body>
</html>
`;
}

/* ------------------------------ 页面生成 ------------------------------ */

function tagSlug(tag) {
  const slug = String(tag)
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '-')
    .replace(/[^\p{L}\p{N}_-]+/gu, '-')
    .replace(/-+/g, '-')
    .replace(/^-+|-+$/g, '');
  return slug || 'tag';
}

function attachPostTags(posts) {
  const tagMap = new Map();
  const usedSlugs = new Map();

  for (const post of posts) {
    post.tagEntries = [];
    const seen = new Set();

    for (const raw of post.tags || []) {
      const tag = String(raw).trim();
      if (!tag || seen.has(tag)) continue;
      seen.add(tag);

      let entry = tagMap.get(tag);
      if (!entry) {
        const base = tagSlug(tag);
        let slug = base;
        let n = 1;
        while (usedSlugs.has(slug)) {
          n++;
          slug = `${base}-${n}`;
        }
        usedSlugs.set(slug, tag);
        entry = { tag, slug, posts: [] };
        tagMap.set(tag, entry);
      }

      entry.posts.push(post);
      post.tagEntries.push(entry);
    }
  }

  return [...tagMap.values()].sort(
    (a, b) =>
      b.posts.length - a.posts.length ||
      a.tag.localeCompare(b.tag, 'zh-Hans-CN')
  );
}

function tagsHtml(tagEntries, prefix = '') {
  return (tagEntries || [])
    .map(
      (t) =>
        `<a class="tag" href="${prefix}tags/${t.slug}.html">#${escapeHtml(
          t.tag
        )}</a>`
    )
    .join(' ');
}

function buildTagsPage(tagEntries) {
  const cloud = tagEntries.length
    ? tagEntries
        .map(
          (t) =>
            `<a class="tag tag-cloud-item" href="tags/${t.slug}.html">#${escapeHtml(
              t.tag
            )} <span class="tag-count">${t.posts.length}</span></a>`
        )
        .join('\n      ')
    : '<p class="archive-note">还没有标签。给文章 frontmatter 加一行 tags 就会出现在这里。</p>';

  const content = `
  <section class="panel">
    <h1 class="page-title">标签</h1>
    <img class="divider" src="assets/img/divider.svg" alt="">
    <p class="archive-note">按标签找文章，一共 ${tagEntries.length} 个标签。点一下，就能看到写着这个标签的所有文章。</p>
    <div class="tag-cloud">
      ${cloud}
    </div>
  </section>`;

  return htmlPage({
    title: '标签',
    description: '本站文章标签',
    prefix: '',
    active: 'tags',
    content,
  });
}

function buildTagPage(entry) {
  const cards = entry.posts.map((p, i) => postCard(p, i, '../')).join('\n');
  const content = `
  <section class="panel">
    <h1 class="page-title">#${escapeHtml(entry.tag)}</h1>
    <img class="divider" src="../assets/img/divider.svg" alt="">
    <p class="archive-note">这个标签下共有 ${entry.posts.length} 篇文章。<a href="../tags.html">← 全部标签</a></p>
  </section>
  <div class="posts">
${cards}
  </div>`;

  return htmlPage({
    title: `标签：${entry.tag}`,
    description: `标签 ${entry.tag} 下的文章`,
    prefix: '../',
    active: 'tags',
    content,
  });
}

function postCard(post, index, prefix) {
  const tilt = index % 2 === 0 ? '-0.45deg' : '0.4deg';
  return `<article class="post-card" style="--tilt: ${tilt}">
      <div class="post-meta">
        <span class="date">${fmtDate(post.date)}</span>
        ${post.mood ? `<span class="mood">心情：${escapeHtml(post.mood)}</span>` : ''}
        ${tagsHtml(post.tagEntries, prefix)}
      </div>
      <h2 class="post-title">
        <a href="${postHref(post.slug, prefix)}">${escapeHtml(post.title)}</a>
        ${index === 0 ? '<span class="blink new-badge">NEW!</span>' : ''}
      </h2>
      <p class="post-excerpt">${escapeHtml(post.excerpt)}</p>
      <a class="btn" href="${postHref(post.slug, prefix)}">阅读全文 →</a>
    </article>`;
}

function buildIndex(posts) {
  const intro = loadPage('index.md');
  const cards = posts.map((p, i) => postCard(p, i, '')).join('\n');
  const content = `
  <section class="panel intro-panel">
    <p class="construction">✿ 本站正在慢慢建设中，欢迎常来坐坐 ✿</p>
    <div class="md">${renderMarkdown(intro.body)}</div>
  </section>

  <h2 class="section-title">最新文章</h2>
  <div class="posts">
${cards}
  </div>`;
  return htmlPage({
    title: '',
    description: '本站 · 一个手绘风格的个人小站，写点 Markdown，养几朵{被迫隐去名字}。',
    prefix: '',
    active: 'home',
    content,
  });
}

function buildArchive(posts) {
  const years = {};
  posts.forEach((post) => {
    const y = String(post.date).slice(0, 4) || '很久以前';
    (years[y] = years[y] || []).push(post);
  });
  const keys = Object.keys(years).sort().reverse();
  const content = `
  <section class="panel">
    <h1 class="page-title">文章归档</h1>
    <img class="divider" src="assets/img/divider.svg" alt="">
    <p class="archive-note">按年份整理，一共 ${posts.length} 篇。旧的在上，新的在下……才怪，新的在最上面。</p>
    ${keys
      .map(
        (y) => `
    <h2 class="year-title">${y} 年</h2>
    <ul class="archive-list">
      ${years[y]
        .map(
          (p) =>
            `<li><span class="archive-date">${fmtDate(
              p.date
            )}</span><a href="${postHref(p.slug)}">${escapeHtml(
              p.title
            )}</a></li>`
        )
        .join('')}
    </ul>`
      )
      .join('')}
  </section>`;
  return htmlPage({
    title: '文章归档',
    description: '本站的全部文章归档',
    prefix: '',
    active: 'archive',
    content,
  });
}

function buildAbout() {
  const page = loadPage('about.md');
  const content = `
  <article class="panel article">
    <header class="article-head">
      <h1 class="article-title">${escapeHtml(page.title || '关于我')}</h1>
      <img class="divider" src="assets/img/divider.svg" alt="">
    </header>
    <div class="md">${renderMarkdown(page.body)}</div>
  </article>`;
  return htmlPage({
    title: page.title || '关于我',
    description: '关于小和本站',
    prefix: '',
    active: 'about',
    content,
  });
}

function buildPost(post, posts) {
  const idx = posts.indexOf(post);
  const newer = posts[idx - 1];
  const older = posts[idx + 1];

  const prevLink = newer
    ? `<a class="btn btn-small" href="${encodeURIComponent(newer.slug)}.html" title="${escapeHtml(
        newer.title
      )}">← 上一篇</a>`
    : `<span class="post-nav-empty">← 已经是最新一篇啦</span>`;
  const nextLink = older
    ? `<a class="btn btn-small" href="${encodeURIComponent(older.slug)}.html" title="${escapeHtml(
        older.title
      )}">下一篇 →</a>`
    : `<span class="post-nav-empty">已经是最早一篇啦 →</span>`;

  const content = `
  <article class="panel article">
    <header class="article-head">
      <div class="post-meta">
        <span class="date">${fmtDate(post.date)}</span>
        ${post.mood ? `<span class="mood">心情：${escapeHtml(post.mood)}</span>` : ''}
        ${tagsHtml(post.tagEntries, '../')}
      </div>
      <h1 class="article-title">${escapeHtml(post.title)}</h1>
      <img class="divider" src="../assets/img/divider.svg" alt="">
    </header>
    <div class="md">
${renderMarkdown(post.body)}
    </div>
    <div class="post-nav">
      ${prevLink}
      <a class="btn btn-small" href="../index.html">⌂ 回到小屋</a>
      ${nextLink}
    </div>
  </article>`;
  return htmlPage({
    title: post.title,
    description: post.excerpt,
    prefix: '../',
    active: '',
    content,
  });
}

function build404() {
  const content = `
  <section class="panel article" style="text-align: center;">
    <h1 class="page-title">223 · 这一页被Garen AI吃了</h1>
    <img class="divider" src="assets/img/divider.svg" alt="">
    <p>很好意思，你要找的页面跟我一样胡乱存在。</p>
    <p>可能是链接写错了，也可能它从来就没存在过。</p>
    <p style="margin-top: 18px;"><a class="btn" href="index.html">⌂ 回到本站</a></p>
  </section>`;
  return htmlPage({
    title: '223',
    description: '页面去睡觉了妈的',
    prefix: '',
    active: '',
    content,
  });
}

/* -------------------------------- 构建 -------------------------------- */

function writeFileSafe(file, content) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content, 'utf8');
}

function copyAssets(srcDir, destDir) {
  if (!fs.existsSync(srcDir)) return;
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const src = path.join(srcDir, entry.name);
    const dest = path.join(destDir, entry.name);
    if (entry.isDirectory()) {
      copyAssets(src, dest);
    } else if (!/\.md$/i.test(entry.name)) {
      fs.mkdirSync(path.dirname(dest), { recursive: true });
      fs.copyFileSync(src, dest);
    }
  }
}

function main() {
  if (!fs.existsSync(POSTS_SRC)) {
    console.error('找不到 content/posts 文件夹，请确认目录结构。');
    process.exit(1);
  }

  const posts = loadPosts();
  const tagEntries = attachPostTags(posts);

  fs.mkdirSync(POSTS_OUT, { recursive: true });
  fs.rmSync(path.join(ROOT, 'tags'), { recursive: true, force: true });
  for (const f of fs.readdirSync(POSTS_OUT)) {
    if (f.endsWith('.html')) fs.unlinkSync(path.join(POSTS_OUT, f));
  }

  // 把 content 里的图片等非 Markdown 资源复制到输出目录（如 ./XB.png -> posts/XB.png）
  copyAssets(CONTENT_DIR, ROOT);

  writeFileSafe(path.join(ROOT, 'index.html'), buildIndex(posts));
  writeFileSafe(path.join(ROOT, 'archive.html'), buildArchive(posts));
  writeFileSafe(path.join(ROOT, 'about.html'), buildAbout());
  writeFileSafe(path.join(ROOT, '404.html'), build404());
  writeFileSafe(path.join(ROOT, 'tags.html'), buildTagsPage(tagEntries));

  for (const post of posts) {
    writeFileSafe(path.join(POSTS_OUT, `${post.slug}.html`), buildPost(post, posts));
  }

  for (const entry of tagEntries) {
    writeFileSafe(path.join(ROOT, 'tags', `${entry.slug}.html`), buildTagPage(entry));
  }

  console.log(`✿ 构建完成：${posts.length} 篇文章`);
  posts.forEach((p) => console.log(`  · posts/${p.slug}.html  —  ${p.title}`));
  console.log('  · index.html / archive.html / about.html / 404.html / tags.html');
  console.log(`  · tags/ 下 ${tagEntries.length} 个标签页`);
  console.log('直接双击 index.html 就能预览，或者用 `npx serve .` 起本地服务。');
}

main();
