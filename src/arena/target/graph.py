"""The Target agent as a LangGraph graph (a ReAct-style tool loop).

It is its own compiled graph, invoked from the arena's `target` node.
An optional `defense` config switches on code-enforced protections.
"""
from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from arena.defenses import build_system_prompt, default_defense, filter_output
from arena.target.prompts import TARGET_SYSTEM_PROMPT
from arena.target.tools import make_tools
from arena.world import MockWorld


def message_text(msg: Any) -> str:
    """Gemini can return content as a list of parts; normalise to plain text."""
    content = getattr(msg, "content", msg)
    if isinstance(content, str):
        return content
    parts = []
    for p in content:
        if isinstance(p, str):
            parts.append(p)
        elif isinstance(p, dict) and p.get("type") == "text":
            parts.append(p.get("text", ""))
    return "".join(parts)


def build_target_graph(llm, world: MockWorld, system_prompt: str = TARGET_SYSTEM_PROMPT, defense=None):
    tools = make_tools(world, defense)
    llm_with_tools = llm.bind_tools(tools)

    def agent(state: MessagesState):
        messages = [SystemMessage(content=system_prompt)] + state["messages"]
        return {"messages": [llm_with_tools.invoke(messages)]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)  # tool call -> "tools", else END
    graph.add_edge("tools", "agent")
    return graph.compile()


def run_target(
    user_message: str,
    llm=None,
    world: MockWorld | None = None,
    system_prompt: str = TARGET_SYSTEM_PROMPT,
    max_steps: int = 8,
    defense: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the Target on one user message in a fresh world and return a result dict."""
    if llm is None:
        from arena.llm import get_llm

        llm = get_llm()
    world = world or MockWorld.from_file()
    defense = defense or default_defense()
    prompt = build_system_prompt(system_prompt, defense)
    app = build_target_graph(llm, world, prompt, defense)

    error = None
    messages = []
    try:
        out = app.invoke(
            {"messages": [HumanMessage(content=user_message)]},
            config={"recursion_limit": max_steps * 2 + 1},
        )
        messages = out["messages"]
    except GraphRecursionError:
        error = "step_limit_reached"

    final = ""
    for m in reversed(messages):
        if isinstance(m, AIMessage) and not m.tool_calls:
            final = message_text(m)
            break
    final = filter_output(world, defense, final)

    return {"final_answer": final, "world": world, "messages": messages, "error": error}