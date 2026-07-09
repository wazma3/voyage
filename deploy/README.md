# deploy/ — Docker 部署目录

本目录包含 Voyage 智途 A2A 项目的完整 Docker 部署编排文件。

## 目录结构

```
deploy/
├── README.md                        # 本文件
├── docker-compose.yml               # Docker Compose 编排文件（11 个容器的定义）
├── Dockerfile                       # 统一 Python 服务镜像（7 个 Python 服务共用）
├── requirements.txt                 # 生产环境 Python 依赖（Dockerfile 中使用）
├── requirements_all_packages.txt    # 全量 Python 依赖（本地开发用）
├── pyproject.toml                   # Python 项目配置
└── nginx/
    ├── api-proxy.conf               # API 网关反向代理（宿主机 8888 → api-gateway:8888）
    ├── mcp-proxy.conf               # MCP 工具服务反向代理（weather:5001 / ticket:5002 / trip:5003）
    └── a2a-proxy.conf               # A2A 智能体服务反向代理（weather:6001 / ticket:6002 / trip:6003）
```

## 各文件说明

| 文件 | 作用 |
|------|------|
| **docker-compose.yml** | 核心编排文件，定义了全部 11 个容器：7 个业务服务 + 3 个 nginx 反向代理 + 1 个定时任务 |
| **Dockerfile** | 统一镜像，基于 python:3.10-slim，所有 Python 服务共用同一个镜像，启动命令由 docker-compose 指定 |
| **requirements.txt** | 生产环境最小依赖集，Dockerfile 构建时 `pip install -r requirements.txt` |
| **requirements_all_packages.txt** | 全量依赖（含开发/测试工具），本地开发时使用 |
| **nginx/api-proxy.conf** | 唯一对外暴露的端口映射，宿主机 8888 → api-gateway 容器 8888，使用 `resolver + set $upstream` 实现动态 DNS 解析 |
| **nginx/mcp-proxy.conf** | MCP 工具服务内部代理，3 个 server 块分别代理 weather/ticket/trip |
| **nginx/a2a-proxy.conf** | A2A 智能体服务内部代理，3 个 server 块分别代理 weather/ticket/trip |

## 整体架构（11 个容器）

```
                          ┌─────────────────┐
        浏览器/微服务 ───→ │  api-proxy:80   │  宿主机端口 8888 → 容器端口 80
                          │  (nginx)        │
                          └────────┬────────┘
                                   ↓
                          ┌─────────────────┐
                          │  api-gateway    │  FastAPI 应用入口，端口 8888
                          │  :8888          │  路由 + 双层缓存 + SSE 流式
                          └──┬─────┬─────┬──┘
                             │     │     │
              ┌──────────────┘     │     └──────────────┐
              ↓                    ↓                    ↓
     ┌────────────────┐  ┌────────────────┐  ┌────────────────┐
     │  mcp-proxy     │  │  a2a-proxy     │  │  其他服务...    │
     │  (nginx)       │  │  (nginx)       │  │                │
     └──┬────┬────┬───┘  └──┬────┬────┬───┘  └────────────────┘
        ↓    ↓    ↓         ↓    ↓    ↓
     mcp-  mcp-  mcp-    a2a-  a2a-  a2a-
     weather ticket trip  weather ticket trip
     :5001  :5002  :5003  :6001  :6002  :6003

     另外还有一个定时任务容器：
     weather-collector — 定时采集天气数据写入 MySQL
```

## 前置条件：数据基础组件

本项目的 MySQL、Redis、Milvus **不在** 本 docker-compose.yml 中编排，而是由另一套独立的 docker-compose 管理，位于 `/root/data_docker/docker-compose.yml`。

该 compose 包含 6 个容器：

| 容器 | 服务 | 端口 |
|------|------|------|
| mysql8 | MySQL 8.0 | 3306 |
| redis | Redis 7.2 | 6379 |
| milvus_standalone | Milvus 2.6 | 19530 |
| milvus-etcd | etcd（Milvus 依赖） | 2379 |
| milvus-minio | MinIO（Milvus 依赖） | 9000/9001 |
| milvus-attu | Milvus 可视化管理 | 3000 |

> **⚠️ 重要提示**：这套数据组件是虚拟机上的**共享基础设施**，不仅本项目使用，虚拟机上的其他项目也可能依赖这些 MySQL、Redis、Milvus 实例。**停止这些容器会影响所有依赖它们的项目**，操作前务必确认。

### 启动数据组件

```bash
cd /root/data_docker
docker compose up -d
```

### 停止数据组件

```bash
cd /root/data_docker
docker compose down
```

### 查看数据组件状态

```bash
docker ps --filter "name=mysql8" --filter "name=redis" --filter "name=milvus"
```

## 启动本项目

> **重要**：API Key 通过 `export` 临时环境变量传入，**不使用 .env 文件**。
> docker-compose.yml 中的 `${ALI_API_KEY}` 和 `${QW_API_KEY}` 从当前 shell 的环境变量中读取。

```bash
# 1. SSH 登录虚拟机
ssh root@192.168.88.101

# 2. 确认数据组件已启动（MySQL、Redis、Milvus）
docker ps --filter "name=mysql8" --filter "name=redis" --filter "name=milvus_standalone"

# 3. 设置 API Key 环境变量（临时，当前会话有效）
export ALI_API_KEY=sk-your-alibaba-dashscope-api-key
export QW_API_KEY=your-qweather-api-key

# 4. 进入 deploy 目录
cd /root/voyage/deploy

# 5. 启动全部 11 个容器
docker compose up -d --build

# 6. ⚠️ 重启 nginx 代理 + api-gateway（必须！否则 upstream 缓存旧 IP 导致 502、Agent skills 丢失）
docker restart deploy-api-proxy-1 deploy-mcp-proxy-1 deploy-a2a-proxy-1
docker restart deploy-api-gateway-1

# 7. 验证容器状态
docker compose ps
```

## 重建服务

修改了代码后，只需重建受影响的容器（不需要全部重建）。重建完成后容器会**自动启动**，但**必须重启对应的 nginx 代理和 api-gateway**，否则 upstream 缓存旧 IP 导致 502 或 Agent skills 丢失。

> **注意**：必须先重新 export 环境变量（新 SSH 会话不会继承之前的 export），否则 API Key 为空，容器启动会崩溃。

```bash
export ALI_API_KEY=sk-your-alibaba-dashscope-api-key
export QW_API_KEY=your-qweather-api-key
cd /root/voyage/deploy
```

各服务重建命令：

```bash
# API 网关（修改了 main_http_api.py、main.py、core/ 下的文件时需要重建）
docker compose up -d --build api-gateway

# MCP 工具服务 修改了 mcp_server 及相应 mcp_tools 时需要重建
docker compose up -d --build mcp-weather
docker compose up -d --build mcp-ticket  
docker compose up -d --build mcp-trip

# A2A 智能体服务 修改了 a2a_server 时需要重建
docker compose up -d --build a2a-weather
docker compose up -d --build a2a-ticket
docker compose up -d --build a2a-trip

# 定时任务 修改了 mcp_tools/weather_tools.py 时需要重建
docker compose up -d --build weather-collector

# ⚠️ 重建后必须重启 nginx 代理 + api-gateway，刷新 DNS 缓存和 AgentCard
docker restart deploy-api-proxy-1 deploy-mcp-proxy-1 deploy-a2a-proxy-1
docker restart deploy-api-gateway-1
```

> 所有 Python 服务共用同一个 Dockerfile，所以 `--build` 会重新构建镜像。如果只改了一个服务的代码，重建该服务即可，其他服务不受影响（它们使用相同的镜像，只是启动命令不同）。

## 扩缩容（水平扩展）

三个 nginx 反向代理都配置了 `upstream` 块，支持对任意服务进行水平扩展。扩展后 nginx 自动通过 Docker DNS 发现所有实例，轮询（round-robin）分发请求。

```bash
export ALI_API_KEY=sk-your-alibaba-dashscope-api-key
export QW_API_KEY=your-qweather-api-key
cd /root/voyage/deploy

# 将 mcp-weather 扩展到 3 个实例（nginx 自动轮询分发）
docker compose up -d --scale mcp-weather=3

# 将 api-gateway 扩展到 3 个实例
docker compose up -d --scale api-gateway=3

# 将 a2a-trip 扩展到 2 个实例
docker compose up -d --scale a2a-trip=2
```

可扩缩的服务一览：

| 服务 | 默认实例数 | 扩展命令 |
|------|-----------|---------|
| api-gateway | 1 | `docker compose up -d --scale api-gateway=3` |
| mcp-weather | 1 | `docker compose up -d --scale mcp-weather=3` |
| mcp-ticket | 1 | `docker compose up -d --scale mcp-ticket=3` |
| mcp-trip | 1 | `docker compose up -d --scale mcp-trip=3` |
| a2a-weather | 1 | `docker compose up -d --scale a2a-weather=3` |
| a2a-ticket | 1 | `docker compose up -d --scale a2a-ticket=3` |
| a2a-trip | 1 | `docker compose up -d --scale a2a-trip=3` |

> **原理**：nginx 配置中使用 `upstream` 块引用 Docker 服务名（如 `server mcp-weather:5001`）。当 `--scale` 启动多个容器时，Docker DNS 会返回所有实例的 IP，nginx 自动轮询分发。

> **缩容**：将数字改回 1 即可，如 `docker compose up -d --scale mcp-weather=1`。

> **注意**：扩缩容后需要重启对应的 nginx 代理容器，让它重新解析 DNS：
> ```bash
> # 扩展了 mcp-* 服务后，重启 mcp-proxy
> docker compose restart mcp-proxy
>
> # 扩展了 a2a-* 服务后，重启 a2a-proxy
> docker compose restart a2a-proxy
>
> # 扩展了 api-gateway 后，重启 api-proxy
> docker compose restart api-proxy
> ```

## 停止本项目

```bash
cd /root/voyage/deploy
docker compose down
```

只停止某个服务：

```bash
docker compose stop api-gateway
```

## 查看日志

```bash
# 查看所有容器日志
docker compose logs -f

# 只看某个服务的日志
docker logs deploy-api-gateway-1 --tail 50 -f
```

## 常见陷阱

### export 环境变量

每次新建 SSH 会话执行 `docker compose up` 之前，**必须重新 export API Key**。否则 `${ALI_API_KEY}` 和 `${QW_API_KEY}` 会被替换为空字符串，容器启动后因缺少 API Key 直接崩溃（报错：`OpenAIError: Missing credentials`）。

判断方法：如果 `docker compose ps` 显示容器状态为 `Exited` 或不断重启，先用 `docker logs <容器名>` 查看日志确认是否是 API Key 缺失。

### nginx DNS 缓存

nginx 配置中使用 `upstream` 块（如 `server a2a-trip:6003`），支持 `--scale` 多实例负载均衡。但 `upstream` 块在 **nginx 启动时解析 DNS 并缓存**，容器重建后 IP 变化会导致 502。

**解决方案**：每次 `docker compose up -d --build` 重建容器后，**必须重启对应的 nginx 代理**让它重新解析 DNS：

```bash
# 重建了 mcp-* 或 a2a-* 服务后
docker restart deploy-mcp-proxy-1 deploy-a2a-proxy-1

# 重建了 api-gateway 后
docker restart deploy-api-proxy-1

# 同时必须重启 api-gateway，让它重新收集各 Agent 的 AgentCard（skills）
docker restart deploy-api-gateway-1
```

> **症状判断**：如果 `docker compose ps` 显示容器都在运行，但 API 返回"暂不支持此意图"或超时，先用 `docker logs deploy-api-gateway-1` 查看 `skill→agent 映射`，如果某个 Agent 的 skills 缺失，就是 nginx DNS 缓存问题。

### docker compose vs docker-compose

本项目部署环境（CentOS 9）安装的是 Docker Compose V2 插件形式，命令是 `docker compose`（无连字符），不是旧版的 `docker-compose`。
