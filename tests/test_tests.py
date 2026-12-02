"""The tests themselves: none hidden by another of the same name, which would never run."""

import ast
import unittest
from pathlib import Path

HERE = Path(__file__).parent


class NoneHidden(unittest.TestCase):
    def test_no_test_class_or_test_is_named_twice_in_a_file(self):
        twice = []
        for path in sorted(HERE.glob("test_*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            classes: dict[str, int] = {}
            for node in tree.body:
                if not isinstance(node, ast.ClassDef):
                    continue
                if node.name in classes:
                    twice.append(f"{path.name}:{node.lineno} class {node.name} (also line {classes[node.name]})")
                classes[node.name] = node.lineno
                methods: dict[str, int] = {}
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"):
                        if item.name in methods:
                            twice.append(f"{path.name}:{item.lineno} {node.name}.{item.name} "
                                         f"(also line {methods[item.name]})")
                        methods[item.name] = item.lineno
        self.assertEqual(twice, [], "a test named twice hides the first, which then never runs")


if __name__ == "__main__":
    unittest.main()
