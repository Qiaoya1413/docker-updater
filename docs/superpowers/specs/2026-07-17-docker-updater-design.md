# Docker 容器自动更新管理器 — 设计文档

**日期:** 2026-07-17  
**状态:** 待用户确认  
**项目目录:** `C:\Users\admin\Desktop\docker容器自动更新`

## 1. 目标

提供一个可 Docker 部署的**管理容器**，带 Web 界面，用于：

- 查看本机已加载的 Docker 容器
- 自定义监控名单（按容器名）
- 定时检测镜像是否有更新（cron 或间隔小时，可配置）
- 发现新镜像后自动重建并启动对应容器
- 通过 Telegram 通知检查/更新结果
- 登录鉴权，避免未授权操作

## 2. 非目标（本期不做）

- 不替代 Portainer 做完整编排/compose 编辑
- 不管理远程 Docker 主机（仅本机 `docker.sock`）
- 不自动更新管理容器自身（防自毁）
- 不做邮件/企业微信等多通道（仅 Telegram）
- 不做多用户 RBAC（单管理员账号即可）

## 3. 架构

```
浏览器 ──HTTP:3009──▶ Web UI（登录）
                          │
                          ▼
                    后端 API（Python FastAPI）
                          │
              ┌───────────┼───────────┐
              ▼           ▼           ▼
         Docker Engine  定时调度器   Telegram Bot API
        (docker.sock)  (APScheduler) (成功/失败通知)
```

### 3.1 组件职责

| 组件 | 职责 |
|------|------|
| Web UI | 登录、仪表盘、容器列表、监控配置、调度、历史、设置 |
| API | 鉴权、容器查询、监控 CRUD、立即检查/更新、配置读写 |
| Docker 客户端 | 列表容器、pull 镜像、对比镜像 ID、重建容器 |
| 调度器 | 按 cron 或 interval 触发全局检查 |
| 通知 | 将更新结果发到 Telegram |
| 存储 | `/data` 下持久化配置、账号、历史 |

### 3.2 部署形态

- 容器名：`docker-updater`
- 端口：`3009:3009`
- 挂载：
  - `/var/run/docker.sock:/var/run/docker.sock`
  - `updater-data:/data`
- 环境变量：初始管理员、时区等
- 重启策略：`unless-stopped`

## 4. Web 页面与功能

### 4.0 UI/UX 质量要求（用户明确要求：前端要漂亮）

界面不做简陋后台表单风，要有现代管理台观感：

- **视觉**：浅色现代管理台为默认（干净白/浅灰底 + 白色卡片），深色可选后续再加；清晰层级、卡片化布局、统一圆角与柔和阴影
- **配色**：浅色背景上克制主色（靛蓝/青蓝）+ 语义色（运行绿、停止灰、有更新琥珀、失败红）；文字高对比、避免刺眼纯白大面积无层次
- **排版**：系统字体栈或 Inter 类无衬线；数字与状态一眼可扫
- **交互**：按钮 hover/active、加载骨架或 spinner、操作成功/失败 toast
- **响应式**：桌面优先，平板/窄屏可纵向堆叠；表格在小屏可卡片化
- **组件**：统计卡片、状态徽章、开关、表格、模态确认（危险操作二次确认）
- **空状态**：无容器/无监控/无历史时有友好插画或文案，不空白吓人
- **实现约束**：可零构建（精美静态 HTML/CSS/JS）或轻量前端；**观感优先于技术炫技**，禁止丑默认 Bootstrap 堆砌

### 4.1 登录页

- 用户名 + 密码
- 居中白色卡片登录，浅色渐变或淡网格背景，不拥挤、偏清爽
- 会话：HTTP-only cookie / JWT（二选一实现时定一种，推荐签名 cookie 或 JWT + HttpOnly）
- 未登录访问 API 返回 401

### 4.2 仪表盘

- 顶部统计卡片：本机容器总数 / 运行中 / 监控中 / 待更新
- 最近一次全局检查时间
- 最近更新结果时间线或列表（带成功/失败色标）
- 一键「立即全局检查」主按钮

### 4.3 容器列表

展示本机所有容器字段：

- 名称、镜像、状态（running/exited 等，彩色徽章）
- 是否在监控名单（开关）
- 相对 registry 是否有更新（上次检查缓存，琥珀「有更新」）

操作：

- 加入 / 移出监控
- 立即检查该容器
- 立即更新该容器（确认弹窗）
- 管理容器自身默认禁用「更新」操作

### 4.4 监控与调度

- 全局调度模式：
  - `interval`：每隔 N 小时
  - `cron`：cron 表达式（如每天 3 点 `0 3 * * *`）
- 监控名单：用户自定义容器名列表
- 监控项可开关（开启才参与定时任务）
- 本期默认：监控且开启 → 有新镜像则**自动重建**
- 表单分区清晰：调度一块、名单一块

### 4.5 更新历史

每条记录：

- 时间
- 容器名
- 旧镜像 ID → 新镜像 ID（或 digest 摘要，可截断显示）
- 结果：success / failed / skipped（彩色徽章）
- 错误信息（若有，可展开）

### 4.6 设置

- 修改管理员密码
- Telegram：启用开关、Bot Token、Chat ID（敏感字段遮罩）
- 全局调度参数
- 可选：更新后清理 dangling 镜像（默认关）
- 保存成功有明确反馈

## 5. 核心流程

### 5.1 检查（定时或手动）

1. 读取启用中的监控名单
2. 对每个目标容器解析其当前镜像引用（`repo:tag`）
3. `docker pull` 该引用
4. 比较：容器当前使用的 Image ID vs pull 后本地最新 Image ID
5. 相同 → 标记 up-to-date  
   不同 → 标记 update-available，并进入自动更新

### 5.2 自动更新（重建）

1. Inspect 原容器，收集可复现配置：
   - 镜像名:tag
   - 端口映射
   - 环境变量
   - 卷/绑定挂载
   - 网络（含额外网络 attach）
   - 重启策略
   - 命令 / entrypoint
   - 工作目录、用户、特权、设备等常见字段（能保留则保留）
2. 停止容器
3. 删除容器（**不删除 named volume 数据**）
4. 用新镜像 + 原配置创建并启动
5. 写入历史；成功与失败均尝试 Telegram 通知
6. 失败时记录完整错误，不静默

### 5.3 边界与失败处理

- pull 失败：记录失败，不删除现有容器
- 重建启动失败：记录失败；尽量不留下「已删旧容器且新容器起不来」的黑洞——实现时优先「先创建新容器再删旧」若名称冲突则采用「rename 旧容器 → 创建新 → 成功后删旧 / 失败则回滚改名」策略（实现阶段选定并写测试）
- 管理容器自身：永不进入自动更新名单（名称匹配 `docker-updater` 或自检 hostname/container id）

## 6. 配置

### 6.1 环境变量（启动时）

| 变量 | 说明 | 默认 |
|------|------|------|
| `ADMIN_USER` | 初始管理员用户名 | `admin` |
| `ADMIN_PASSWORD` | 初始管理员密码 | 必填（无默认强密码则拒绝启动或生成随机并打日志） |
| `PORT` | 监听端口 | `3009` |
| `TZ` | 时区 | `Asia/Shanghai` |
| `DATA_DIR` | 数据目录 | `/data` |
| `SECRET_KEY` | 会话签名密钥 | 首次生成并持久化到 `/data` |

### 6.2 持久化配置（`/data/config.json` 或 SQLite）

| 项 | 说明 | 默认 |
|----|------|------|
| schedule.mode | `interval` \| `cron` | `interval` |
| schedule.interval_hours | 间隔小时 | `6` |
| schedule.cron | cron 表达式 | `0 3 * * *` |
| monitors[] | `{ name, enabled }` | `[]` |
| telegram.enabled | 是否通知 | `false` |
| telegram.bot_token | Bot Token | 空 |
| telegram.chat_id | Chat ID | 空 |
| prune_dangling | 更新后是否 prune dangling | `false` |

### 6.3 部署示例

```yaml
services:
  docker-updater:
    build: .
    container_name: docker-updater
    ports:
      - "3009:3009"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - updater-data:/data
    environment:
      - ADMIN_USER=admin
      - ADMIN_PASSWORD=change-me
      - TZ=Asia/Shanghai
    restart: unless-stopped

volumes:
  updater-data:
```

Windows Docker Desktop 下 `docker.sock` 路径由 Desktop 提供；compose 仍使用标准 sock 挂载即可。

## 7. 技术栈

| 层 | 选型 |
|----|------|
| 后端 | Python 3.12 + FastAPI |
| Docker | docker SDK for Python |
| 调度 | APScheduler |
| 前端 | 精美现代管理台单页（优先零构建：语义化 HTML + 精心 CSS + 原生 JS；观感要求见 §4.0） |
| 存储 | SQLite（账号 hash、历史）+ JSON 配置 或 全 SQLite；推荐 SQLite 统一 |
| 容器 | 官方 python slim 基础镜像 + Dockerfile |

## 8. API 草图（实现可微调）

- `POST /api/login` / `POST /api/logout`
- `GET /api/dashboard`
- `GET /api/containers`
- `POST /api/monitors` / `DELETE /api/monitors/{name}` / `PATCH /api/monitors/{name}`
- `POST /api/check`（全局或指定容器）
- `POST /api/update/{name}`
- `GET /api/history`
- `GET|PUT /api/settings`

全部需登录（login 除外）。

## 9. Telegram 通知内容

至少包含：

- 事件类型：检查完成 / 更新成功 / 更新失败
- 容器名
- 镜像
- 时间
- 失败原因（若有）

## 10. 安全

- 强制登录
- 密码哈希存储（bcrypt/argon2）
- Token/密钥不进镜像层
- 仅挂载 docker.sock，不额外暴露 Docker TCP
- 生产建议仅内网访问 3009；可选后续加反向代理 HTTPS（本期不强制）

## 11. 验收标准

1. `docker compose up -d` 后可访问 `http://localhost:3009` 并登录  
2. 能列出本机容器并加入监控  
3. 可配置 interval 与 cron 两种调度并生效  
4. 模拟/真实有新镜像时能自动重建容器且数据卷保留  
5. 更新成功/失败能收到 TG 消息  
6. 管理容器自身不会被自动更新  
7. 重启管理容器后配置与历史不丢失  
8. Web 界面达到 §4.0 观感标准（浅色现代、卡片化、状态色、加载/空状态、危险操作确认），不是简陋默认表单页  

## 12. 已确认的产品决策

- 方案：纯自建管理容器（方案 B）
- 监控范围：用户指定容器名
- 调度：cron + interval 均可配置
- 更新策略：有新镜像则自动重建
- 通知：Telegram
- 鉴权：用户名密码
- Web 端口：3009
- UI：现代、好看的**浅色**管理台（白/浅灰底、卡片、语义色、toast/确认）
