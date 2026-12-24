"""Verify one synthetic trace via LangSmith write and read-back, with no database or model."""

import asyncio
import os

from langsmith.utils import LangSmithNotFoundError

from app import agent_trace


def check():
    client = agent_trace._client()
    if not client:
        raise SystemExit("请先在服务端设置 LANGSMITH_TRACING=true 和 LANGSMITH_API_KEY。")
    project = os.getenv("LANGSMITH_PROJECT", "").strip() or agent_trace.DEFAULT_PROJECT
    with agent_trace.turn("check", synthetic=True) as root, root.span("check.context", synthetic=True) as child:
        child.record(ok=True)
    if not root.id or not child.id:
        raise SystemExit("未能创建测试记录，请检查 SDK 配置。")
    print(f"项目 {project} · Trace ID {root.id}", flush=True)
    client.flush(timeout=10)
    asyncio.run(verify(client, project, root.id, child.id))


async def verify(client, project, root_id, child_id):
    for delay in (0, 1, 2, 4):
        await asyncio.sleep(delay)
        try:
            project_id = client.read_project(project_name=project).id
        except LangSmithNotFoundError:
            continue
        rows = client.runs.query(
            project_ids=[str(project_id)],
            trace_id=root_id,
            selects=["ID", "TRACE_ID", "END_TIME", "OUTPUTS"],
        )
        finished = {r.id: r.outputs async for r in rows if r.trace_id == root_id and r.end_time}
        if root_id in finished and (finished.get(child_id) or {}).get("ok") is True:
            print("已从 LangSmith 读回完整测试记录和子步骤。")
            return
    raise SystemExit("未能读回完整记录，请用上面的 ID 检查项目、写入权限、采样率与索引延迟。")


def main():
    try:
        check()
    except Exception as exc:
        raise SystemExit(f"LangSmith 检查未完成（{type(exc).__name__}），请检查区域、工作区和读写权限。") from None


if __name__ == "__main__":
    main()
