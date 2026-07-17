# Docker 容器自动更新管理器

带浅色 Web 管理界面的 Docker 容器定时检测与自动更新工具。

仓库: https://github.com/haoyu010/docker-updater  
镜像: `ghcr.io/haoyu010/docker-updater`

## 快速启动（推荐用镜像）

```bash
docker run -d \
  --name docker-updater \
  -p 3009:3009 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v updater-data:/data \
  -e ADMIN_USER=admin \
  -e ADMIN_PASSWORD=change-me \
  -e TZ=Asia/Shanghai \
  --restart unless-stopped \
  ghcr.io/haoyu010/docker-updater:latest
```

或使用 compose:

```bash
# 修改 ADMIN_PASSWORD 后
docker compose up -d
```

浏览器: http://localhost:3009  
默认账号: `admin` / `change-me`（请立刻改掉）

> 私有 GHCR 包需先登录:  
> `echo $GITHUB_TOKEN | docker login ghcr.io -u haoyu010 --password-stdin`  
> 并在 GitHub 包设置里允许拉取。

## 功能

- 登录鉴权 + 浅色 Web 管理台
- 查看本机容器、自定义监控名单
- 间隔 / Cron 定时检查
- 有更新自动重建（保留卷与常见配置）
- 版本号 tag 可自动升到仓库最新 semver
- Telegram 通知

## 版本与 Docker 构建

当前版本见 [`VERSION`](./VERSION)。

**每次功能/修复升级建议先 bump 版本再推送：**

```bash
# Windows / 任意环境
python scripts/bump_version.py patch   # 1.0.0 -> 1.0.1
# python scripts/bump_version.py minor
# python scripts/bump_version.py major

git add VERSION
git commit -m "chore: bump version"
git push origin master
```

推送到 `master` 后，GitHub Actions 会自动构建并推送：

- `ghcr.io/haoyu010/docker-updater:latest`
- `ghcr.io/haoyu010/docker-updater:1.0.1`
- `ghcr.io/haoyu010/docker-updater:v1.0.1`

也可在 Actions 里手动 **Run workflow** 并选择 `patch/minor/major` 自动改版本并构建。

### 本地构建

```bash
VERSION=$(tr -d '\r\n' < VERSION)
docker build --build-arg VERSION=$VERSION -t ghcr.io/haoyu010/docker-updater:$VERSION .
docker tag ghcr.io/haoyu010/docker-updater:$VERSION ghcr.io/haoyu010/docker-updater:latest
```

## Telegram

1. 找 @BotFather 创建 Bot，拿到 Token  
2. 获取 Chat ID  
3. 在 Web「设置」中填写并启用  

## 本地开发

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\pip install -r requirements.txt
$env:ADMIN_PASSWORD="testpass"
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 3009
```

## 注意

- 需要挂载 `docker.sock`
- 默认不会更新名为 `docker-updater` 的自身容器
