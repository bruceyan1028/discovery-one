from __future__ import annotations

from app.collectors.html_list import parse_html_items

ZHIPU_HTML = """
<html><body>
<a href="https://www.zhipuai.cn/zh/research/1">Old nav link</a>
<script>
{"id":164,"title_zh":"GLM-5.4：瞄向泛Coding","title_en":null,"createAt":"2026-11-22T16:00:00.000Z"}
{"id":156,"title_zh":"GLM-5V-Turbo发布：多模态Coding基座模型","title_en":null,"createAt":"2026-04-01T16:00:00.000Z"}
{"id":164,"title_zh":"GLM-5.4：瞄向泛Coding","title_en":null,"createAt":"2026-11-22T16:00:00.000Z"}
{"id":155,"title_zh":"GLM-5-Turbo：龙虾增强的基座模型","title_en":null,"createAt":"2026-03-15T16:00:00.000Z"}
</script>
<a href="/zh/research/1">Old nav link</a>
</body></html>
"""


def test_zhipu_research_parser_dedupes_and_sorts():
    items = parse_html_items(
        ZHIPU_HTML,
        "https://www.zhipuai.cn/zh/research",
        {"list_parser": "zhipu_research", "content_type": "article", "max_items": 10},
    )
    assert [item.url for item in items] == [
        "https://www.zhipuai.cn/zh/research/164",
        "https://www.zhipuai.cn/zh/research/156",
        "https://www.zhipuai.cn/zh/research/155",
    ]
    assert items[0].title == "GLM-5.4：瞄向泛Coding"
    assert items[0].published == "2026-11-22T16:00:00.000Z"


def test_html_list_css_selectors_still_work():
    html = """
    <article><h2><a href="/news/a">First article title</a></h2><p>Summary A</p></article>
    <article><h2><a href="/news/b">Second article title</a></h2><p>Summary B</p></article>
    """
    items = parse_html_items(
        html,
        "https://example.com/news",
        {
            "item_selector": "article",
            "link_selector": "h2 a",
            "summary_selector": "p",
            "max_items": 10,
        },
    )
    assert len(items) == 2
    assert items[1].url == "https://example.com/news/b"
    assert items[1].summary == "Summary B"
