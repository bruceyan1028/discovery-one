"""Run with python -m scripts.harness_demo. Only the model is simulated."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import qa_agent, research_harness
from app.config import Settings
from app.db import Database
from app.research_harness import HarnessError

QUESTIONS = ("查一下门票多少钱？", "仅根据 [2] 回答，门票多少钱？", "仅根据 [3] 回答，门票多少钱？")
HISTORY = [
    {
        "question": "活动怎么参加？",
        "answer": "活动预告称票价为 99 元 [1]，主办方在访谈中提醒要预约 [2]。",
        "sources": {1: "notice", 2: "talk"},
    }
]


def example_db(folder: str) -> Database:
    db = Database(f"sqlite:///{Path(folder) / 'example.db'}")
    db.init_schema()
    for record, title, summary in [
        ("notice", "公众号预告", "本场活动的门票为 99 元。"),
        ("talk", "播客访谈", "主办方提醒，领取门票要提前预约。"),
    ]:
        db.insert(
            "signals",
            {
                "signal_id": record,
                "source_id": title,
                "title": title,
                "summary": summary,
                "url": f"https://example.org/{record}",
                "url_key": record,
                "dedup_key": record,
                "content_type": "article",
                "published_at": 1700000000000,
                "fetched_at": 1700000000000,
                "relevance": 1,
            },
        )
    return db


def trace(db, question, *, tracing=False):
    calls = []

    def simulated_model(config, messages, limit, *, step):
        # Fixed planner and selector. The writer deliberately repeats the price
        # anywhere in its input, including history, to expose context leakage.
        data = json.loads(messages[-1]["content"])
        if research_harness.PLAN in messages[0]["content"]:
            stage, text = "规划", '{"queries":["门票"]}'
        elif research_harness.SELECT in messages[0]["content"]:
            stage, text = "筛选", '{"read":[1,2]}'
        else:
            stage = "回答"
            text = (
                "预告标价 99 元 [1]。" if "99 元" in str(messages) else "访谈只提到需要预约，未说明票价 [2]。"
            )
        calls.append(
            {
                "stage": stage,
                "history": len(messages[1:-1]) // 2,
                "sources": [row["id"] for row in data["materials"]],
                "price": "99 元" in str(messages),
            }
        )
        step.token()
        yield {"type": "delta", "text": text}

    request = qa_agent.AskRequest(mode="research", question=question, history=HISTORY)
    events = []
    with (
        patch.object(qa_agent, "_completion", simulated_model),
        patch.object(research_harness, "_search", wraps=research_harness._search) as search,
    ):
        try:
            events.extend(qa_agent.ask_stream(db, Settings.from_env(), {}, request, tracing=tracing))
            answer = events[-1]["answer"]
        except HarnessError as exc:
            answer = str(exc)
    searches = [call.args[2] for call in search.call_args_list]
    result = {"question": question, "searches": searches, "calls": calls, "answer": answer}
    if events and "trace_id" in events[-1]:
        result["trace_id"] = events[-1]["trace_id"]
    return result


def main():
    print("离线实验 · 虚构资料，模拟模型，真实检索与上下文组装")
    print("[1] 公众号预告提到 99 元  ·  [2] 播客访谈只提到预约")
    with TemporaryDirectory() as folder:
        db = example_db(folder)
        for question in QUESTIONS:
            run = trace(db, question)
            print(f"\n输入  {question}")
            print(f"过程  关键词检索 {len(run['searches'])} 次，模型调用 {len(run['calls'])} 次")
            for call in run["calls"]:
                sources = "".join(f"[{i}]" for i in call["sources"]) or "无"
                price = "可见" if call["price"] else "不可见"
                print(f"      {call['stage']} ← 历史 {call['history']} 轮，资料 {sources}，99 元{price}")
            print(f"输出  {run['answer']}")


if __name__ == "__main__":
    main()
