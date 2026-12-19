"""README examples must reproduce byte-for-byte.

Every fenced block in README.md whose first line starts with
``$ python3 -m whenproof`` is executed; the remaining lines of the
block must equal the command's stdout exactly.
"""

import os
import shlex
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _readme_examples():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    examples = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("$ python3 -m whenproof"):
            command = lines[i][2:]
            output = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                output.append(lines[i])
                i += 1
            examples.append((command, "\n".join(output) + "\n"))
        i += 1
    return examples


class ReadmeExampleTests(unittest.TestCase):
    def test_readme_has_examples(self):
        self.assertGreaterEqual(len(_readme_examples()), 4)

    def test_readme_examples_reproduce_byte_for_byte(self):
        for command, expected in _readme_examples():
            argv = shlex.split(command)
            self.assertEqual(argv[:3], ["python3", "-m", "whenproof"])
            result = subprocess.run(
                [sys.executable, "-m", "whenproof"] + argv[3:],
                cwd=ROOT, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, command)
            self.assertEqual(result.stdout, expected, command)

    def test_readme_ai_disclosure_present(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            text = " ".join(fh.read().lower().split())
        for phrase in ("ai-use disclosure", "planning", "code generation",
                       "test generation", "audit assistance",
                       "solo human entrant"):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
