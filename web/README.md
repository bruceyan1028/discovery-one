# Discovery One

一个以 **TypeScript + React 19 + Vite** 构建的中文 AI 资讯工作台：左侧是可折叠的玻璃质感导航栏，中间是分类文章列（平台聚合 / 频道），右侧是阅读器，另有「日报」「订阅」两个可视化面板。

> 这是 Discovery One 工作台的前端源码（vendor 在本仓库 `web/`）。
> 构建：仓库根目录 `make web-app`（产物拷到 `site/app`，由 API 在 `/app/` 提供）。
> 开发：`npm run dev`，`/api` 代理到 :8080。

## UI 约定（列表行）

- **条目的元信息行固定两列**：来源（或频道）在左、更新时间在最右。实现统一使用 `ArticleList.module.css` 的 `.meta`（`grid-template-columns: minmax(0, 1fr) auto`），时间列自带 `margin-left: auto` 兜底。
- 任何新的列表行都必须复用该结构，**不得**自行绘制时间位置或另起间距；标题过长只截断来源名，时间永远贴右。
- **全文导航**：任何带章节的阅读视图（论文、长文等）在阅读列**左上方**显示可收缩的「目录」按钮，展开为浮动的章节面板（编号 + 标题、当前章节高亮），点击跳转后自动收起；数据来自视图 payload 的 `toc`，没有章节就不显示。新增视图类型只要提供 `toc` 即自动获得该能力。
- 其他类型的「新鲜度」文案（如订阅页的「2 小时前」）不属于更新时间列，保持左对齐随说明文字排版。

## 本地运行

```bash
npm install
npm run dev      # 开发预览
npm run build    # 构建到 dist/
npm run preview  # 预览构建产物
npm run lint     # oxlint
```

Node 需要 `^20.19.0 || >=22.12.0`（Vite 8 的要求），建议 Node 22 LTS。

## 单文件版本

```bash
npm run singlefile
```

会在 `dist/discovery-one.html` 生成一个约 1 MB 的自包含 HTML：JS、CSS 全部内联，字体与股票 logo 转成 data URI，不依赖任何外部文件或网络，双击即可用浏览器打开。也可以直接把它发给别人或挂到静态托管上。

部署到 GitHub Pages 的子路径时，请在 `vite.config.ts` 里设置 `base: './'`（或 `/仓库名/`）。

## 数据与资源

- 新闻、频道、股票行情与信号源数据默认是本地演示数据（`src/` 下的 TS 模块）；API 可用时，订阅、推送等写操作走同源 `/api`。
- 字体：Host Grotesk、Newsreader（OFL 许可证，见 `public/fonts`）。
- 企业 logo 仅作示例展示，商标归各自公司所有。

## 结构速览

```
src/
  components/       侧栏、文章列、阅读器、日报、订阅与链路图
  lib/              侧栏布局引擎、主题、时间轴与缓动
  articles.ts       ｜ channels.ts ｜ sources.ts ｜ daily.ts   数据
  styles/tokens.css 黑白两套设计变量
public/fonts       自托管可变字体
public/logos       24 个股票 logo
scripts/singlefile.mjs  单文件打包
```
