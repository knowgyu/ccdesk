"""docs/requirements.md와 시험이 어긋나지 않는지, 그리고 품질 기준."""
import ast
import os
import re
import subprocess
import sys
import time

from harness import HERE, SPINNER, Case

ROOT = HERE.parent


class Requirements(Case):
    def test_요구사항마다_적힌_시험이_정말_있다(self):
        doc = (ROOT / "docs" / "requirements.md").read_text("utf-8")
        there = {name for p in HERE.rglob("test_*.py") for name in re.findall(r"def (test_\w+)", p.read_text("utf-8"))}
        rows = re.findall(r"^\| ((?:FR|NFR)\d+).*$", doc, re.M)
        self.assertEqual(len(rows), len(set(rows)))
        for line in re.findall(r"^\| (?:FR|NFR)\d+.*$", doc, re.M):
            named = re.findall(r"`(test_\w+)`", line)
            self.assertTrue(named, "시험이 없어요: " + line[:40])
            self.assertEqual([n for n in named if n not in there], [], line[:40])
        for line in re.findall(r"^\| UC\d+.*$", doc, re.M):
            needs = re.findall(r"\bN?FR\d+", line)
            self.assertTrue(needs and set(needs) <= set(rows), line[:40])

    def test_네트워크를_쓰지_않는다(self):
        for path in (ROOT / "src").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                for name in names:
                    self.assertNotRegex(name, r"^(socket|ssl|http|urllib\.request|ftplib|smtplib|asyncio)", path.name)

    def test_너무_옛_Python이면_버전을_알려준다(self):
        code = "import runpy, sys; sys.version_info = (3, 7, 1); runpy.run_path(%r)" % str(ROOT / "src" / "__main__.py")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8")
        self.assertIn("Python 3.8 이상이 필요해요. 지금은 3.7", result.stderr)

    def test_대화가_천_개여도_빨리_켜지고_CPU를_적게_쓴다(self):
        w = self.world(rows=50)
        folders = [w.folder("f%02d" % i) for i in range(50)]
        sids = [w.conversation(folders[i % 50], "대화 %d번" % i, age=60 * i, talked=False) for i in range(1000)]
        began = time.monotonic()
        w.ccdesk()
        w.wait_for("대화 0번")
        self.assertLess(time.monotonic() - began, 2)
        w.start("대화 0번")
        w.set_status(sids[0], "busy")
        w.wait_mark("대화 0번", SPINNER)
        pid = w.panes(role="list")[0]["pid"]
        before = cpu(pid)
        time.sleep(3)
        self.assertLess((cpu(pid) - before) / 3, 0.15)


def cpu(pid):
    with open("/proc/%s/stat" % pid) as f:
        stat = f.read().rsplit(")", 1)[1].split()
    return (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
