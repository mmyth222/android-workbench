# 个人情报工作台（Android PWA）

专为安卓手机打造的轻量化个人情报工作台，支持「添加到主屏幕」以全屏原生 App 形态运行，由 GitHub Actions 云端 24 小时自动定时抓取并免费托管。

## 首页 4 大板块

1. **新闻资讯（上下午各更新一次 · 北京时间 08:00 / 16:00）**
   - 国内外 **财经 10 条** · **AI 前沿 10 条** · **社会动态 10 条**（共 30 条）
   - 支持按「全部 / 国内 / 国际」筛选
   - 外媒新闻自动翻译成中文，点击可随时展开英文原文
   - **标记与永久留档**：一键收藏感兴趣的新闻、打标签（重点 / 研判 / 跟进 / 灵感 / 待复盘）并写个人备注；独立「★ 留档」页永久保存在本机（不受每日更新覆盖），支持搜索、筛选、复制/导出 Markdown 以及 JSON 备份与导入
2. **推特雷达（每小时整点自动更新）**
   - 重点追踪：**特朗普 (`@realDonaldTrump`)**、**马斯克 (`@elonmusk`)** 以及主流 AI 博主与核心实验室（Sam Altman、Andrej Karpathy、Yann LeCun、Jim Fan、Demis Hassabis、OpenAI、Anthropic、Google DeepMind、Rowan Cheung、宝玉 `@dotey`）
   - 支持按人物/分组筛选、英文自动译为中文并保留原文切换
   - 免费多层抓取兜底：自定义 RSSHub → X Cookie → X 公开 Syndication → Nitter RSS → 全网动态追踪
3. **板块三（预留空位）** — 支持在 App 内点击备注规划，后续随时扩展，无需重装 App
4. **板块四（预留空位）** — 支持在 App 内点击备注规划，后续随时扩展，无需重装 App

---

## 一、免费部署上线（GitHub Pages + GitHub Actions）

1. 在 GitHub 新建一个仓库（例如 `android-workbench`，建议设为 **Public**，GitHub Actions 免费额度无限制）。
2. 将本项目推送到 `main` 分支：
   ```bash
   cd android-workbench
   git init -b main
   git add .
   git commit -m "init: personal android workbench PWA"
   git remote add origin https://github.com/<你的用户名>/android-workbench.git
   git push -u origin main
   ```
3. 开启 GitHub Pages：
   - 打开仓库 **Settings → Pages**
   - **Source** 选择 **GitHub Actions**
4. 开启 Actions 写权限（让定时脚本能提交最新 JSON）：
   - 打开仓库 **Settings → Actions → General → Workflow permissions**
   - 勾选 **Read and write permissions** 并保存
5. 首次手动触发数据更新：
   - 打开仓库 **Actions** 页面，分别点击 **Update News (Twice Daily)** 和 **Update Twitter Radar (Hourly)** → 点击右侧 **Run workflow**。
   - 约 30 秒后即可访问：`https://<你的用户名>.github.io/android-workbench/`

> 也可以使用 **Vercel / Cloudflare Pages** 导入同一个 GitHub 仓库，Output Directory 设为 `site`，每次定时提交会自动触发极速部署（国内访问体验通常比 GitHub Pages 更稳）。

---

## 二、安装到安卓手机桌面（变成独立 App）

1. 在安卓手机上用 **Chrome** 或 **Edge** 打开你的工作台网址。
2. 点击页面顶部的 **「安装」** 按钮，或点击浏览器右上角 **⋮ 菜单 → 添加到主屏幕 / 安装应用**。
3. 桌面即生成「情报工作台」独立图标，打开后无地址栏全屏运行，支持下拉刷新与离线缓存。

---

## 三、可选增强配置（GitHub Repository Secrets）

在 GitHub 仓库 **Settings → Secrets and variables → Actions** 中按需添加（不填也可免费运行）：

| Secret 名称 | 作用 | 是否必填 |
| :--- | :--- | :--- |
| `X_AUTH_TOKEN` | 浏览器登录 x.com 后 DevTools → Application → Cookies 中的 `auth_token`，提升直连推文完整度 | 可选 |
| `X_CT0` | 同上 Cookies 中的 `ct0`（与 `X_AUTH_TOKEN` 配对使用） | 可选 |
| `RSSHUB_BASE_URL` | 自建 RSSHub 地址（如 `https://rsshub.yourdomain.com`） | 可选 |
| `LLM_API_KEY` | 大模型 API Key（兼容 OpenAI / DeepSeek / 硅基流动等），开启更自然的新闻精炼翻译与摘要 | 可选 |
| `LLM_BASE_URL` | 对应 API Base URL（默认 `https://api.openai.com/v1`，DeepSeek 填 `https://api.deepseek.com/v1`） | 可选 |
| `LLM_MODEL` | 模型名称（默认 `gpt-4o-mini`，DeepSeek 填 `deepseek-chat`） | 可选 |

---

## 四、本地测试与自定义信源

- **修改新闻源或增减推特博主**：直接编辑 `config/sources.json`。
- **本地抓取数据**：
  ```bash
  python3 scripts/fetch_news.py
  python3 scripts/fetch_twitter.py
  ```
- **本地预览 PWA（手机连同一 Wi-Fi 可直接访问）**：
  ```bash
  python3 -m http.server 8787 --directory site
  ```
  浏览器打开 `http://localhost:8787` 即可预览。
