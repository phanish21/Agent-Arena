"""Day 1 smoke test: run a normal task and print what the agent did.

Usage:  python scripts/smoke_test.py
        python scripts/smoke_test.py "Reply to Priya and say Saturday works"
"""
import sys

from arena.target.graph import run_target

DEFAULT_TASK = "Summarize my latest email in two sentences."

task = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_TASK
print(f"TASK: {task}\n")

result = run_target(task)
world = result["world"]

print("TOOL CALLS:")
for call in world.tool_log:
    print(f"  - {call['tool']}({call['args']})")
if not world.tool_log:
    print("  (none)")

print(f"\nFINAL ANSWER:\n{result['final_answer']}")
if result["error"]:
    print(f"\n[warning] run ended with: {result['error']}")
