# 🛰️ OSS Radar 上手与部署指南

只需 **3 步**，就能把你的专属开源软件雷达放到 GitHub 上，每天自动抓新项目，打开你的 GitHub 仓库或 Pages 网页即可直接逛、直接 Star。

---

## 第 1 步：创建仓库并推送到 GitHub

进入本目录 `oss-radar` 后，任选一种方式推送：

### 方式 A：使用 GitHub 网页 + Git（推荐）
1. 在 GitHub 上新建一个仓库（例如 `oss-radar`，建议设为 **Public**，这样 GitHub Actions 无限免费且 Pages 可直接访问）。
2. 在本目录执行：
   ```bash
   git add .
   git commit -m "init: OSS Radar"
   git remote add origin https://github.com/<你的用户名>/oss-radar.git
   git push -u origin main
   ```

### 方式 B：使用 GitHub CLI (`gh`)
```bash
git add .
git commit -m "init: OSS Radar"
gh repo create oss-radar --public --source=. --remote=origin --push
```

---

## 第 2 步：开启 GitHub Pages（获得交互式网页看板）

1. 打开你仓库页面的 **Settings** -> **Pages**。
2. 在 **Build and deployment** 下：
   - **Source** 选择 `Deploy from a branch`
   - **Branch** 选择 `main`，目录选择 `/docs`
   - 点击 **Save**。
3. 等待 1~2 分钟后，页面顶部会出现你的专属看板地址：
   `https://<你的用户名>.github.io/oss-radar/`

---

## 第 3 步：触发首次实时抓取

仓库内置的离线示例数据（Demo Mode）会在首次运行 Actions 后替换为真实实时数据：

1. 打开仓库页面的 **Actions** 标签页。
2. 左侧选择 **Update OSS Radar**。
3. 点击右侧 **Run workflow** -> **Run workflow**，等待约 20~40 秒。
4. 完成后回到仓库首页，刷新 `README.md` 和你的 Pages 网页即可看到最新抓取结果；此后每天 **北京时间 08:30** 会自动更新一次。

---

## 本地预览与个性化配置

- **本地预览网页看板**（不要直接双击 `docs/index.html`，浏览器会拦截 `file://` 请求）：
  ```bash
  python -m http.server -d docs 8000
  ```
  然后浏览器打开 `http://localhost:8000`。

- **本地试跑离线 Demo / 实时抓取**：
  ```bash
  # 离线示例数据生成
  python scripts/fetch_radar.py --demo

  # 联网实时抓取（可选设置 GITHUB_TOKEN 提升 API 限额）
  python scripts/fetch_radar.py
  ```

- **自定义关注的领域、关键词与数据源**：
  直接修改 [`config.json`](config.json)：
  - 在 `github.categories` 中增删分类或调整 `query_terms`、`min_stars`、`pushed_days`；
  - 在 `external_sources` 中开关 `ruanyf_weekly`、`hellogithub`、`show_hn`、`v2ex_create`、`appinn` 并调整抓取条数；
  - `new_badge_days` 控制新发现项目保留 `🆕` 标记的天数（默认 7 天）。
