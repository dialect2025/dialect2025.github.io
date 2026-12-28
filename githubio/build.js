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
  name: '花的笔记记录。',
  tagline: "Sisirapuspa Notebook",
  marquee: '☁ 欢迎来阅读花的笔记 ✿ 留言请issue ✿ 本站最佳浏览分辨率 800×600 ☁',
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
  const plain = body
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*>\s?/gm, '')
    .replace(/[*_`#>~]/g, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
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
  return files
    .map((file) => {
      const raw = fs.readFileSync(path.join(POSTS_SRC, file), 'utf8');
      const { data, body } = parseFrontmatter(raw);
      const slug = data.slug || file.replace(/\.md$/, '');
      return {
        slug,
        title: data.title || slug,
        date: data.date || '1970-01-01',
        tags: Array.isArray(data.tags) ? data.tags : data.tags ? [data.tags] : [],
        mood: data.mood || '',
        excerpt: data.excerpt || makeExcerpt(body),
        body,
      };
    })
    .sort((a, b) => String(b.date).localeCompare(String(a.date)));
}

/* ----------------------------- Markdown ------------------------------ */

function renderInline(text) {
  const codes = [];
  let s = String(text).replace(/`([^`]+)`/g, (_, c) => {
    codes.push(c);
    return `%%CODE${codes.length - 1}%%`;
  });

  s = escapeHtml(s);

  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, url) => {
    return `<img src="${url}" alt="${alt}" loading="lazy">`;
  });
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
    return `<a href="${url}">${label}</a>`;
  });
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>');
  s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');

  s = s.replace(/%%CODE(\d+)%%/g, (_, i) => {
    return `<code>${escapeHtml(codes[Number(i)])}</code>`;
  });

  return s;
}

function isBlockStart(line) {
  return (
    /^```/.test(line) ||
    /^#{1,6}\s/.test(line) ||
    /^\s*>\s?/.test(line) ||
    /^\s*[-*+]\s+/.test(line) ||
    /^\s*\d+\.\s+/.test(line) ||
    /^\s*([-*_])(\s*\1){2,}\s*$/.test(line)
  );
}

function renderBlocks(md) {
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
    const fence = line.match(/^```\s*([\w-]*)\s*$/);
    if (fence) {
      i++;
      const lang = fence[1] || '';
      const buf = [];
      while (i < lines.length && !/^```\s*$/.test(lines[i])) {
        buf.push(lines[i]);
        i++;
      }
      i++;
      out.push(
        `<pre><code${lang ? ` class="language-${lang}"` : ''}>${escapeHtml(
          buf.join('\n')
        )}</code></pre>`
      );
      continue;
    }

    /* 标题 */
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      const level = h[1].length;
      out.push(`<h${level}>${renderInline(h[2].trim())}</h${level}>`);
      i++;
      continue;
    }

    /* 分割线 */
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      out.push('<hr>');
      i++;
      continue;
    }

    /* 引用（便签纸） */
    if (/^\s*>\s?/.test(line)) {
      const buf = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        buf.push(lines[i].replace(/^\s*>\s?/, ''));
        i++;
      }
      out.push(`<blockquote>${renderBlocks(buf.join('\n'))}</blockquote>`);
      continue;
    }

    /* 无序列表 */
    if (/^\s*[-*+]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*+]\s+/, ''));
        i++;
      }
      out.push(
        `<ul>${items.map((t) => `<li>${renderInline(t)}</li>`).join('')}</ul>`
      );
      continue;
    }

    /* 有序列表 */
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ''));
        i++;
      }
      out.push(
        `<ol>${items.map((t) => `<li>${renderInline(t)}</li>`).join('')}</ol>`
      );
      continue;
    }

    /* 普通段落 */
    const buf = [];
    while (i < lines.length && !blank(lines[i]) && !isBlockStart(lines[i])) {
      buf.push(lines[i]);
      i++;
    }
    const html = renderInline(buf.join('\n')).replace(/\n/g, '<br>');
    out.push(`<p>${html}</p>`);
  }

  return out.join('\n');
}

function renderMarkdown(md) {
  return renderBlocks(md);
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
    ${navItem(prefix, active, 'about', 'about.html', '❀ 关于我')}
    <a class="nav-btn" href="mailto:jasmine@example.com">✉ 写信给我</a>
  </nav>`;
}

function sidebar(prefix) {
  return `
  <section class="side-box">
    <h3 class="side-title">花想告诉你的</h3>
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
    <p>本站不使用 Cookie、不追踪访客、没有算法推荐，只有花。</p>
  </footer>`;
}

function htmlPage({ title, description, prefix = '', active = '', content }) {
  const pageTitle = title
    ? `${title} · ${SITE.name}`
    : `${SITE.name} · ${SITE.tagline}`;
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(pageTitle)}</title>
  <meta name="description" content="${escapeHtml(description || '手绘 90s 风格的个人小站')}">
  <meta name="author" content="Fleur">
  <link rel="icon" href="${prefix}assets/img/favicon.svg" type="image/svg+xml">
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
</body>
</html>
`;
}

/* ------------------------------ 页面生成 ------------------------------ */

function tagsHtml(tags) {
  return tags.map((t) => `<span class="tag">#${escapeHtml(t)}</span>`).join(' ');
}

function postCard(post, index, prefix) {
  const tilt = index % 2 === 0 ? '-0.45deg' : '0.4deg';
  return `<article class="post-card" style="--tilt: ${tilt}">
      <div class="post-meta">
        <span class="date">${fmtDate(post.date)}</span>
        ${post.mood ? `<span class="mood">心情：${escapeHtml(post.mood)}</span>` : ''}
        ${tagsHtml(post.tags)}
      </div>
      <h2 class="post-title">
        <a href="${prefix}posts/${post.slug}.html">${escapeHtml(post.title)}</a>
        ${index === 0 ? '<span class="blink new-badge">NEW!</span>' : ''}
      </h2>
      <p class="post-excerpt">${escapeHtml(post.excerpt)}</p>
      <a class="btn" href="${prefix}posts/${post.slug}.html">阅读全文 →</a>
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
    description: '本站 · 一个手绘风格的个人小站，写点 Markdown，养几朵花。',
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
            )}</span><a href="posts/${p.slug}.html">${escapeHtml(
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
    ? `<a class="btn btn-small" href="${newer.slug}.html" title="${escapeHtml(
        newer.title
      )}">← 上一篇</a>`
    : `<span class="post-nav-empty">← 已经是最新一篇啦</span>`;
  const nextLink = older
    ? `<a class="btn btn-small" href="${older.slug}.html" title="${escapeHtml(
        older.title
      )}">下一篇 →</a>`
    : `<span class="post-nav-empty">已经是最早一篇啦 →</span>`;

  const content = `
  <article class="panel article">
    <header class="article-head">
      <div class="post-meta">
        <span class="date">${fmtDate(post.date)}</span>
        ${post.mood ? `<span class="mood">心情：${escapeHtml(post.mood)}</span>` : ''}
        ${tagsHtml(post.tags)}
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

function main() {
  if (!fs.existsSync(POSTS_SRC)) {
    console.error('找不到 content/posts 文件夹，请确认目录结构。');
    process.exit(1);
  }

  const posts = loadPosts();

  fs.mkdirSync(POSTS_OUT, { recursive: true });
  for (const f of fs.readdirSync(POSTS_OUT)) {
    if (f.endsWith('.html')) fs.unlinkSync(path.join(POSTS_OUT, f));
  }

  writeFileSafe(path.join(ROOT, 'index.html'), buildIndex(posts));
  writeFileSafe(path.join(ROOT, 'archive.html'), buildArchive(posts));
  writeFileSafe(path.join(ROOT, 'about.html'), buildAbout());
  writeFileSafe(path.join(ROOT, '404.html'), build404());

  for (const post of posts) {
    writeFileSafe(path.join(POSTS_OUT, `${post.slug}.html`), buildPost(post, posts));
  }

  console.log(`✿ 构建完成：${posts.length} 篇文章`);
  posts.forEach((p) => console.log(`  · posts/${p.slug}.html  —  ${p.title}`));
  console.log('  · index.html / archive.html / about.html / 404.html');
  console.log('直接双击 index.html 就能预览，或者用 `npx serve .` 起本地服务。');
}

main();
