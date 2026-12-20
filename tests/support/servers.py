import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI


async def eventually(check: Callable[[], bool], within_seconds: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + within_seconds
    while not check():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"still false after {within_seconds} s")
        await asyncio.sleep(0.02)


@asynccontextmanager
async def running_server(app: FastAPI) -> AsyncIterator[str]:
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", lifespan="on")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    await eventually(lambda: server.started, within_seconds=5)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task
