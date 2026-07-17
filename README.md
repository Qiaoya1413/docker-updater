# Docker 容器自动更新管理器

带浅色 Web 管理界面的 Docker 容器定时检测与自动更新工具。

## 快速启动

```bash
# 修改 docker-compose.yml 中的 ADMIN_PASSWORD
docker compose up -d --build
```

浏览器打开: http://localhost:3009

默认账号：`admin` / `change-me`（请立刻改掉）

## 功能

- 登录鉴权
- 查看本机容器
- 自定义监控名单
- 间隔 / Cron 定时检查镜像
- 有更新自动重建容器（保留卷与常见配置）
- Telegram 通知

## Telegram

1. 找 @BotFather 创建 Bot，拿到 Token  
2. 获取 Chat ID  
3. 在 Web「设置」中填写并启用  

## 本地开发

```bash
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
$env:ADMIN_PASSWORD="testpass"
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 3009
```

## 注意

- 需要挂载 `docker.sock`
- 默认不会更新名为 `docker-updater` 的自身容器
