"""The CI workflow: a step that tries again has time to, inside its own limit."""

import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "ci.yml"


class InstallFfmpeg(unittest.TestCase):
    def test_every_try_fits_inside_the_step_limit(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        step = text[text.index("- name: Install ffmpeg"):]
        step = step[:step.index("\n      - name:", 1)]
        limit = int(re.search(r"timeout-minutes:\s*(\d+)", step).group(1)) * 60
        tries = len(re.search(r"for try in ([\d ]+);", step).group(1).split())
        loop = step[step.index("for try in"):step.index("done")]
        # Each command in a try has its own limit, written where it runs, so they can be added up.
        for said in ("update", "install", "dpkg"):
            calls = [c for c in re.split(r"&&|\n", loop) if re.search(rf"\b{said}\b", c)]
            self.assertTrue(calls and all(re.search(r"timeout \d+", c) for c in calls), f"{said} has no limit of its own")
        each = sum(int(s) for s in re.findall(r"timeout (\d+)", loop)) + sum(int(s) for s in re.findall(r"sleep (\d+)", loop))
        self.assertLess(tries * each, limit, f"{tries} tries of up to {each} s do not fit in {limit} s")
        job = text[:text.index("- name: Install ffmpeg")]
        self.assertLess(limit, int(re.findall(r"timeout-minutes:\s*(\d+)", job)[-1]) * 60)
