"""Data insights: model leaderboard, trending repos, funding, hot products."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

log = logging.getLogger("insights")


def get_model_leaderboard() -> list[dict[str, Any]]:
    """Mock model leaderboard with LMSYS Arena style data."""
    return [
        {
            "rank": 1,
            "name": "Claude Fable 5.2",
            "org": "Anthropic",
            "elo": 1432,
            "delta": 8,
            "category": "Flagship",
            "cost_1m": 15.0,
            "updated": "2026-12-07",
        },
        {
            "rank": 2,
            "name": "GPT-6-turbo",
            "org": "OpenAI",
            "elo": 1418,
            "delta": -3,
            "category": "Flagship",
            "cost_1m": 12.0,
            "updated": "2026-12-06",
        },
        {
            "rank": 3,
            "name": "Gemini 4 Ultra",
            "org": "Google",
            "elo": 1405,
            "delta": 5,
            "category": "Flagship",
            "cost_1m": 10.0,
            "updated": "2026-12-07",
        },
        {
            "rank": 4,
            "name": "Claude Opus 5.5",
            "org": "Anthropic",
            "elo": 1392,
            "delta": 2,
            "category": "Premium",
            "cost_1m": 45.0,
            "updated": "2026-12-05",
        },
        {
            "rank": 5,
            "name": "Llama 4 405B",
            "org": "Meta",
            "elo": 1378,
            "delta": 0,
            "category": "Open",
            "cost_1m": 0.0,
            "updated": "2026-12-04",
        },
    ]


def get_trending_repos() -> list[dict[str, Any]]:
    """Mock GitHub/HuggingFace trending repos."""
    return [
        {
            "name": "anthropics/claude-mcp",
            "platform": "github",
            "stars": 18200,
            "stars_today": 342,
            "description": "Model Context Protocol SDK",
            "language": "Python",
            "url": "https://github.com/anthropics/claude-mcp",
        },
        {
            "name": "openai/swarm-agents",
            "platform": "github",
            "stars": 15800,
            "stars_today": 289,
            "description": "Multi-agent orchestration framework",
            "language": "TypeScript",
            "url": "https://github.com/openai/swarm-agents",
        },
        {
            "name": "meta-llama/llama4",
            "platform": "huggingface",
            "downloads": "2.4M",
            "downloads_week": "142K",
            "description": "Llama 4 405B base model",
            "task": "text-generation",
            "url": "https://huggingface.co/meta-llama/llama4",
        },
        {
            "name": "Qwen/Qwen4-35B-A3B",
            "platform": "huggingface",
            "downloads": "1.8M",
            "downloads_week": "98K",
            "description": "Qwen 4 with 3-bit quantization",
            "task": "text-generation",
            "url": "https://huggingface.co/Qwen/Qwen4-35B-A3B",
        },
    ]


def get_funding_events() -> list[dict[str, Any]]:
    """Mock recent AI funding events."""
    today = datetime.now()
    return [
        {
            "company": "Harvey AI",
            "round": "Series C",
            "amount_usd": 150000000,
            "valuation_usd": 1800000000,
            "lead": "Sequoia Capital",
            "date": (today - timedelta(days=2)).strftime("%Y-%m-%d"),
            "category": "Legal AI",
        },
        {
            "company": "Cohere",
            "round": "Series D",
            "amount_usd": 500000000,
            "valuation_usd": 5200000000,
            "lead": "Nvidia",
            "date": (today - timedelta(days=5)).strftime("%Y-%m-%d"),
            "category": "Foundation Model",
        },
        {
            "company": "Cognition AI",
            "round": "Series B",
            "amount_usd": 175000000,
            "valuation_usd": 2000000000,
            "lead": "Founders Fund",
            "date": (today - timedelta(days=8)).strftime("%Y-%m-%d"),
            "category": "AI Agent",
        },
        {
            "company": "Physical Intelligence",
            "round": "Series A",
            "amount_usd": 70000000,
            "valuation_usd": 400000000,
            "lead": "Khosla Ventures",
            "date": (today - timedelta(days=12)).strftime("%Y-%m-%d"),
            "category": "Robotics",
        },
    ]


def get_hot_products() -> list[dict[str, Any]]:
    """Mock trending AI products/applications."""
    return [
        {
            "name": "ChatGPT",
            "company": "OpenAI",
            "category": "Chat",
            "users": "300M+",
            "trend": "stable",
            "score": 95,
        },
        {
            "name": "Claude",
            "company": "Anthropic",
            "category": "Chat",
            "users": "120M+",
            "trend": "up",
            "score": 93,
        },
        {
            "name": "Cursor",
            "company": "Anysphere",
            "category": "Coding",
            "users": "15M+",
            "trend": "up",
            "score": 91,
        },
        {
            "name": "Midjourney",
            "company": "Midjourney",
            "category": "Image",
            "users": "25M+",
            "trend": "stable",
            "score": 89,
        },
        {
            "name": "Perplexity",
            "company": "Perplexity AI",
            "category": "Search",
            "users": "60M+",
            "trend": "up",
            "score": 87,
        },
        {
            "name": "Sora",
            "company": "OpenAI",
            "category": "Video",
            "users": "8M+",
            "trend": "up",
            "score": 85,
        },
    ]
