"""Control graphs for the local Agent Server, without application data or tools."""

from app.chat_flow import build_graph as chat_graph
from app.research_flow import build_graph as research_graph

chat = chat_graph(studio=True)
research = research_graph(studio=True)
