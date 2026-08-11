"""
需求：SmartVoyage FastAPI后端服务器，提供REST API接口
多用户隔离：每个请求携带 user_id，每次创建独立 ChatService 实例

核心 API：
  /api/chat           → 同步对话（带双层缓存）
  /api/chat/stream     → SSE 流式对话（假流式，逐字 yield）
  /api/chat_async      → 异步提交 + 轮询结果
  /api/chat_result     → 查询异步任务结果
  /api/memory          → 查看用户记忆状态
  /api/memory/clear    → 清空用户记忆
  /api/memory/profile  → 更新用户偏好
  /api/agents          → 查看所有子代理名片
  /health              → 健康检查
"""
import os
import json
import asyncio
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from utils import CONFIG
from utils import logger
from main import ChatService
from core.cache_manager import CacheManager
# 启动时即创建全局缓存实例（Redis + Milvus 双层缓存）
_cache = CacheManager()

app = FastAPI(title="SmartVoyage API", description="基于A2A的旅行智能助手")

class ChatRequest(BaseModel):
    user_id: str
    message: str
class ProfileRequest(BaseModel):
    user_id: str
    profile: dict

# 创建静态文件目录
os.makedirs("./static", exist_ok=True)
# 前后端不分离：前端(页面)通过后端返回给浏览器（前端没有自己的服务器）
# 前后端分离：前端（页面）通过自己服务器返回给浏览器

@app.get("/")
async def index():
    """返回前端页面"""
    return FileResponse("static/index.html")


@app.post("/api/chat")
async def chat(request: ChatRequest):
    """
    同步对话接口
    流程：Cache 命中 → 直接返回 | Cache 未命中 → ChatService → 双写缓存 → 返回

    Redis/Milvus/pymysql 全是同步阻塞调用，直接调用会卡住 uvicorn 事件循环。
        用 asyncio.to_thread() 把阻塞调用丢进线程池，事件循环保持响应。
    """
    # ── 1. 双层缓存检查（丢线程池 + 容错降级）──
    try:
        cached = await asyncio.to_thread(
            _cache.get,
            request.user_id, request.message
        )
    except Exception as e:
        logger.warning("缓存读取失败，降级直连: %s", e)
        cached = None
    if cached:
        return {"status": "success", "message": cached, "cached": True}

    # ── 2. 缓存未命中，创建 ChatService（构造含 yaml读取+MySQL记忆加载）──
    svc = await asyncio.to_thread(ChatService, request.user_id)
    try:
        response, cacheable = await svc.chat(request.message)

        # ── 3. 写入双层缓存（丢线程池 + 容错降级）──
        if cacheable:
            try:
                await asyncio.to_thread(
                    _cache.set,
                    request.user_id, request.message, response
                )
            except Exception as e:
                logger.warning("缓存写入失败: %s", e)
    finally:
        await asyncio.to_thread(svc.memory._db.close)  # 释放 MySQL 连接

    return {"status": "success", "message": response}


async def sse_generator(user_id: str, message: str):
    """
    SSE 流式生成器
    - 缓存命中：逐字 yield 缓存内容（模拟打字机效果）
    - 缓存未命中：调用 chat() 拿完整结果 → 逐字 yield → 写入缓存
    """
    # ── 1. 尝试读取双层缓存（丢线程池 + 容错降级）──
    try:
        # 阻塞调用丢线程池。
        cached_response = await asyncio.to_thread(_cache.get, user_id, message)
    except Exception:
        cached_response = None
    if cached_response:
        for char in cached_response:
            yield f"data: {json.dumps({'chunk': char}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.05)
        yield "data: [DONE]\n\n"
        return

    # ── 2. 缓存未命中，调用 chat 拿完整结果，逐字推送模拟流式 ──
    svc = await asyncio.to_thread(ChatService, user_id)
    try:
        full_response, cacheable = await svc.chat(message)
        for char in full_response:
            yield f"data: {json.dumps({'chunk': char}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.03)

        # ── 3. 流式结束后，写入双层缓存 ──
        if cacheable:
            try:
                await asyncio.to_thread(_cache.set, user_id, message, full_response)
            except Exception:
                pass
    finally:
        await asyncio.to_thread(svc.memory._db.close)  # 释放 MySQL 连接

    yield "data: [DONE]\n\n"


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest):
    """发送消息，流式获取回复（SSE）"""
    return StreamingResponse(
        sse_generator(request.user_id, request.message),
        media_type="text/event-stream"
    )


@app.get("/api/memory")
async def get_memory(user_id: str):
    """获取指定用户的记忆状态"""
    svc = ChatService(user_id)
    return {"status": "success", "data": svc.get_memory_state()}


@app.post("/api/memory/clear")
async def clear_memory(user_id: str):
    """清空指定用户的记忆 + 双层缓存"""
    svc = ChatService(user_id)
    svc.clear_memory()
    _cache.flush_user(user_id)  # 👈 连带清空该用户的双层缓存
    return {"status": "success", "message": "记忆与缓存已清空"}


@app.post("/api/memory/profile")
async def update_profile(request: ProfileRequest):
    """更新指定用户的偏好"""
    svc = ChatService(request.user_id)
    svc.update_user_profile(request.profile)
    return {"status": "success", "message": "用户偏好已更新"}


@app.get("/api/agents")
async def get_agents():
    """查看所有子代理名片 — 无用户维度，使用 system 身份"""
    svc = ChatService(user_id="system")
    return {"status": "success", "data": svc.get_agent_cards()}


# 后台异步任务跟踪：redis_key → asyncio.Task
# 用于避免同一请求重复提交后台任务
_tasks: dict[str, asyncio.Task] = {}

@app.post("/api/chat_async")
async def chat_async(request: ChatRequest):
    """
    异步提交任务
    - 缓存命中 → 直接返回结果
    - 已有进行中任务 → 返回 redis_key 让前端轮询
    - 无缓存无任务 → 创建后台 Task 执行，返回 redis_key
    """
    # ── 1. 双层缓存检查（丢线程池）──
    try:
        cached = await asyncio.to_thread(_cache.get, request.user_id, request.message)
    except Exception:
        cached = None
    if cached:
        return {"status": "completed", "message": cached, "cached": True}

    # ── 2. 构造唯一标识 key ──
    redis_key = CacheManager._k(request.user_id, request.message)

    # ── 3. 已有进行中的任务则直接返回 ──
    # _tasks[redis_key].done() 判断asyncio.Task任务是否完成
    if redis_key in _tasks and not _tasks[redis_key].done():
        return {"status": "processing", "redis_key": redis_key}

    # ── 4. 启动后台任务：chat → 写缓存 ──
    async def _run():
        """asyncio.Task后台任务：chat → 写缓存"""
        # 虽然是在后台运行，但它仍然运行在事件循环线程上
        # 后台 asyncio.Task 内部仍有阻塞 DB/Redis/Milvus 调用，会卡事件循环。
        # 用 asyncio.to_thread() 把阻塞调用丢线程池，与其他请求并行。
        svc = await asyncio.to_thread(ChatService, request.user_id)
        try:
            response, cacheable = await svc.chat(request.message)
            if cacheable:
                try:
                    await asyncio.to_thread(_cache.set, request.user_id, request.message, response)
                except Exception:
                    pass
        except Exception as e:
            logger.error("[user_id=%s] 异步任务异常: %s", request.user_id, e)
            _cache.set(request.user_id, request.message, 'error')
        finally:
            await asyncio.to_thread(svc.memory._db.close)  # 释放 MySQL 连接
            # _tasks.pop()不需要to_thread，纯内存操作 纳秒级完成 不会阻塞
            _tasks.pop(redis_key, None)

    # 创建并启动后台任务
    _tasks[redis_key] = asyncio.create_task(_run())
    return {"status": "processing", "redis_key": redis_key}


@app.post("/api/chat_result")
async def chat_result(request: ChatRequest):
    """轮询异步任务结果 — 查询 Redis 精确缓存"""
    result = _cache.exact_get(request.user_id, request.message)
    if result:
        return {"status": "completed", "message": result}
    return {"status": "processing"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=CONFIG.SERVER_HOST,
        port=CONFIG.SERVER_PORT,
    )