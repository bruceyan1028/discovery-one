"""Explicit, provider-scoped loopback pairing for the hosted workbench on macOS."""

import os
import secrets
import subprocess
import sys
import time
from threading import Lock
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from . import local_agents as agents

ORIGIN = "https://discovery-one-dev.modelbest.co"
ORIGINS = {ORIGIN}
PORT = 18743


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=300)
    source: str = Field(max_length=300)
    summary: str = Field(max_length=2000)


class BridgeRequest(agents.AgentRequest):
    mentions: list[str] = Field(default_factory=list, max_length=0)
    signals: list[Attachment] = Field(default_factory=list, max_length=3)


def approve(agent, origin):
    name = {"codex": "Codex", "claude": "Claude Code"}[agent]
    message = f"允许 {origin} 使用本机 {name} 进行 30 分钟只读问答？将发送一次 OK 测试并使用账号额度。"
    if agent == "claude" and os.getenv("DISCOVERY_CLAUDE_USER_SETTINGS") == "1":
        message += " Claude 将使用你的用户配置。"
    script = f'display dialog "{message}" with title "Discovery One" buttons {{"取消", "允许连接"}} default button 1 cancel button 1 giving up after 60'
    result = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, timeout=70)
    return result.returncode == 0 and "允许连接" in result.stdout.decode()


def create_bridge():
    app = FastAPI(openapi_url=None)
    sessions = {}
    pairing = Lock()

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        headers = request.headers
        if (not request.client or request.client.host != "127.0.0.1"
                or headers.getlist("host") != [f"127.0.0.1:{PORT}"]
                or len(headers.getlist("origin")) != 1 or headers["origin"] not in ORIGINS
                or any(k.startswith(("forwarded", "x-forwarded", "x-real-ip", "proxy-", "via")) for k in headers)):
            return Response(status_code=403)
        if request.method == "OPTIONS":
            response = Response(status_code=204, headers={
                "Access-Control-Allow-Methods": "POST",
                "Access-Control-Allow-Headers": "Authorization, Content-Type",
                "Access-Control-Allow-Private-Network": "true",
            })
        elif request.method != "POST" or headers.get("content-type") != "application/json":
            response = Response(status_code=403)
        else:
            response = await call_next(request)
        response.headers["Access-Control-Allow-Origin"] = headers["origin"]
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/{provider}/connect")
    def connect(request: Request, provider: Literal["codex", "claude"]):
        binary = agents._binary(provider)
        if not binary:
            raise HTTPException(404, "请先安装对应的本机客户端并登录")
        if not pairing.acquire(blocking=False):
            raise HTTPException(409, "请先完成当前授权")
        try:
            origin = request.headers["origin"]
            if not approve(provider, origin):
                raise HTTPException(403, "已取消本机授权")
            token = secrets.token_urlsafe(32)
            sessions[origin, provider] = (token, binary, time.monotonic() + 1800)
            return {"token": token}
        finally:
            pairing.release()

    @app.post("/{provider}/{action}")
    def respond(request: Request, provider: str, action: Literal["verify", "ask", "disconnect"], body: BridgeRequest):
        key = (request.headers["origin"], provider)
        session = sessions.get(key)
        if not session or time.monotonic() >= session[2] or not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), f"Bearer {session[0]}".encode()):
            raise HTTPException(401)
        if body.agent != provider:
            raise HTTPException(403)
        if action == "disconnect":
            sessions.pop(key, None)
            return Response(status_code=204)
        if action == "verify":
            body = BridgeRequest(agent=provider, question="只回复 OK")
        signals = [item.model_dump() for item in body.signals]
        turn = agents.AgentRequest(**body.model_dump(exclude={"signals"}))
        return StreamingResponse(agents.sse(None, None, turn, session[1], signals=signals),
                                 media_type="text/event-stream")

    return app


def main():
    if sys.platform != "darwin" or not os.access(agents._SANDBOX, os.X_OK):
        sys.exit("需要 macOS 和 sandbox-exec")
    uvicorn.run(create_bridge(), host="127.0.0.1", port=PORT, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
