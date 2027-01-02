"""No task is started and let go of.

asyncio holds its tasks by weak references only. A task whose result nobody keeps is destroyed at the next garbage
collection if what it waits for holds nothing else, and whatever it carried ends there: the stand-in for Bluetooth in
box/tests/lab lost an invitation's link that way on 2027-01-02 ("Task was destroyed but it is pending!"). In the
Bluetooth bridge itself that would be CarPlay ending in the car for no reason anybody could find. So every
create_task() and ensure_future() in the Python of this repository has to be kept by somebody: assigned, stored,
awaited or passed on.
"""
import ast
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
STARTS = {"create_task", "ensure_future"}


def let_go(source):
    """The lines where a task is started as a statement of its own, its result dropped."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            called = node.value.func
            if (called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", None)) in STARTS:
                lines.append(node.lineno)
    return lines


class TasksAreHeld(unittest.TestCase):
    def test_the_check_sees_a_task_that_is_let_go(self):
        self.assertEqual(let_go("import asyncio\nasync def f():\n    asyncio.create_task(g())\n"), [3])
        self.assertEqual(let_go("async def f(loop):\n    loop.create_task(g())\n    asyncio.ensure_future(g())\n"), [2, 3])
        self.assertEqual(let_go("async def f():\n    task = asyncio.create_task(g())\n    tasks.add(loop.create_task(g()))\n"
                                "    await asyncio.ensure_future(g())\n    return asyncio.create_task(g())\n"), [])

    def test_no_task_is_started_and_let_go_of(self):
        found, read = [], 0
        for top in ("box", "openwrt", "tools"):
            for path in sorted((REPO / top).rglob("*.py")):
                if "deps" in path.parts or "__pycache__" in path.parts:
                    continue   # other people's code, as it came
                read += 1
                found += [f"{path.relative_to(REPO)}:{line}" for line in let_go(path.read_text(encoding="utf-8"))]
        self.assertGreater(read, 50, "the programs were read")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
