# 茉莉小屋 · 手绘 90s 风 GitHub Pages 博客

一个**零依赖**的迷你静态博客：

- 主色 `#eb507e`，手绘粉 + 纸片 + 胶带 + 茉莉花
- 完整的 90 年代 / 00 年代初个人主页元素：滚动公告、访客计数器、小徽章、网页联盟、800×600、闪烁 NEW
- 文章用 Markdown 写，一个 `node build.js` 生成全站
- 纯静态，直接扔进 GitHub Pages 就能上线

## 目录结构

```
githubio/
├── build.js                # 零依赖的小型 SSG
├── content/
│   ├── index.md            # 首页欢迎语
│   ├── about.md            # 关于页
│   └── posts/              # 文章源文件（Markdown）
├── posts/                  # 生成的 HTML 文章（勿手改）
├── assets/
│   ├── css/style.css       # 全部样式，改 --brand 即可换主色
│   ├── js/retro.js         # 计数器、时钟、花瓣光标
│   └── img/*.svg           # 手绘茉莉花、花环、分割线、平铺背景
├── index.html              # 生成物
├── archive.html
├── about.html
├── 404.html
└── .nojekyll
```

## 本地预览

1. 安装 [Node.js](https://nodejs.org/)（16 或更高）。
2. 在本目录运行：

   ```bash
   node build.js
   ```

3. 直接双击 `index.html` 就能看；或者用任意静态服务器：

   ```bash
   npx serve .
   ```

## 写一篇新文章

在 `content/posts/` 下新建 `my-post.md`：

```md
---
title: 文章标题
date: 2026-12-30
tags: [随笔, 生活]
mood: 平静
excerpt: 列表里显示的一句话简介（可省略，会自动截取）
---
正文从这里开始，支持标题、加粗、列表、引用、代码块、链接、图片等。
```

然后重新运行：

```bash
node build.js
```

## 换成你自己的信息

- 邮箱占位符 `jasmine@example.com`：全局替换成你的邮箱（`build.js` 和 `content/` 里都有）。
- 站点名「茉莉小屋」：改 `build.js` 里的 `SITE.name` 和 `header()` 里的标题。
- 时间、计数器：`assets/js/retro.js` 里的初始访问数和 `build.js` 里的“最后更新”文案。
- 主色：改 `assets/css/style.css` 里的 `--brand`。

## 部署到 GitHub Pages

1. 在 GitHub 新建仓库：`你的用户名.github.io`（个人主页仓库）。
2. 在本目录初始化并推送（把文件名放在仓库根目录，不要把 `githubio/` 再套一层）：

   ```bash
   git init
   git add .
   git commit -m "茉莉小屋开张"
   git branch -M main
   git remote add origin https://github.com/你的用户名/你的用户名.github.io.git
   git push -u origin main
   ```

3. 打开仓库 `Settings → Pages`：
   - Source 选 **Deploy from a branch**
   - Branch 选 `main`，目录选 `/ (root)`，保存。
4. 等一两分钟，访问 `https://你的用户名.github.io`。

以后写完文章，`node build.js` 后 `git push` 就会自动更新。

> 注意：GitHub Pages 免费账户的站点是**公开**的，仓库也必须是公开的。如果希望“只有自己能看”，可以把仓库连到 **Cloudflare Pages**，再用 Cloudflare Zero Trust 的 Access 加邮箱一次性验证码；仓库可以保持私有。

## Markdown 支持范围

`build.js` 内置的小解析器支持：标题、段落、加粗、斜体、删除线、行内代码、代码块、引用、无序/有序列表、链接、图片、分割线。足够写个人博客，不支持复杂表格和脚注（想扩展也只要改 `build.js` 里的 `renderBlocks` / `renderInline`）。

## 手绘风格在哪里

- 字体：优先用系统楷体 / Comic Sans，离线可用，不依赖外部字体。
- 边框：歪歪扭扭的不对称圆角 `--wobble`。
- 装饰：胶带、顶部茉莉花环、角落小花、纸纹点阵、平铺的茉莉花背景。
- 花瓣光标：`retro.js` 里，鼠标移动时掉几片花瓣（触屏和“减少动态效果”下自动关闭）。
- `#eb507e` 贯穿标题、按钮、标签、计数器、阴影。
