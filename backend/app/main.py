from __future__ import annotations

import asyncio
import contextlib
import json

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.api.routes import router
from app.config import settings
from app.database import init_db

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix=settings.api_prefix)


@app.on_event("startup")
def on_startup() -> None:
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()


@app.websocket("/ws/jobs")
async def jobs_websocket(websocket: WebSocket) -> None:
    await websocket.accept()

    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis.pubsub()
    await pubsub.subscribe(settings.redis_pubsub_channel)

    async def listen_for_disconnect() -> None:
        while True:
            await websocket.receive_text()

    disconnect_task = asyncio.create_task(listen_for_disconnect())

    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("type") == "message":
                data = message.get("data")
                if isinstance(data, str):
                    await websocket.send_text(data)
                else:
                    await websocket.send_text(json.dumps(data, default=str))

            if disconnect_task.done():
                break
    except WebSocketDisconnect:
        pass
    finally:
        disconnect_task.cancel()
        with contextlib.suppress(Exception):
            await disconnect_task
        await pubsub.unsubscribe(settings.redis_pubsub_channel)
        await pubsub.close()
        await redis.close()
