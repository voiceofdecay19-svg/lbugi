"""Plan-and-execute loop for agent_task: LLM plans tool steps, we run them, LLM summarises."""
from __future__ import annotations

import json
import re

from actions._util import llm, llm_json, log

MAX_STEPS = 8
_FORBIDDEN = {"agent_task", "shutdown_hexed", "save_memory"}


def _catalog() -> str:
    from actions.declarations import TOOL_DECLARATIONS
    lines = []
    for d in TOOL_DECLARATIONS:
        if d["name"] in _FORBIDDEN:
            continue
        params = ", ".join(d["parameters"].get("properties", {}))
        first = d["description"].split(". ")[0][:140]
        lines.append(f"- {d['name']}({params}): {first}")
    return "\n".join(lines)


def _fill(value, results: list[str]):
    if isinstance(value, str):
        def sub(m):
            tok = m.group(1)
            if tok == "prev":
                return results[-1] if results else ""
            if tok.startswith("step") and tok[4:].isdigit():
                i = int(tok[4:]) - 1
                return results[i] if 0 <= i < len(results) else ""
            return m.group(0)
        return re.sub(r"\{\{(\w+)\}\}", sub, value)
    if isinstance(value, dict):
        return {k: _fill(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, results) for v in value]
    return value


def run_goal(goal: str, player=None, speak=None) -> str:
    from actions import registry

    prompt = (
        f"GOAL: {goal}\n\nAvailable tools:\n{_catalog()}\n\n"
        f"Plan at most {MAX_STEPS} sequential tool calls. Later steps may reference earlier output with "
        '"{{step1}}", "{{step2}}" or "{{prev}}" inside string arguments (e.g. content to save to a file). '
        'Return JSON: {"steps":[{"tool":"name","args":{...},"why":"short"}]}. '
        "Use only the listed tools and only the listed parameters."
    )
    plan = llm_json(prompt)
    steps = plan.get("steps", []) if isinstance(plan, dict) else []
    steps = [s for s in steps if isinstance(s, dict) and s.get("tool") not in _FORBIDDEN][:MAX_STEPS]
    if not steps:
        raise RuntimeError("could not plan any steps for that goal")

    results: list[str] = []
    for i, step in enumerate(steps, 1):
        name = step.get("tool", "")
        args = _fill(step.get("args") or {}, results)
        log(player, f"SYS: agent step {i}/{len(steps)} → {name}")
        try:
            res = registry.run_tool(name, args, player, speak, allow_background=False)
        except Exception as e:
            res = f"ERROR: {e}"
        results.append(str(res)[:6000])

    digest = "\n".join(f"{i}. {s.get('tool')}: {r[:400]}" for i, (s, r) in enumerate(zip(steps, results), 1))
    try:
        summary = llm(
            f"Goal: {goal}\nStep results:\n{digest}\n\nIn one or two short spoken sentences, tell the user what was "
            "accomplished and anything that failed. No markdown.", prefer="or")
    except Exception:
        summary = digest[:300]
    if speak:
        speak(f"[TASK COMPLETE] Goal: {goal}. Outcome: {summary} Tell the user briefly.")
    log(player, f"SYS: agent task done — {summary[:120]}")
    return summary
