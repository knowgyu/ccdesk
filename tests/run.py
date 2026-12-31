#!/usr/bin/env python3
"""시험을 한 번에 돌린다: python3 tests/run.py [이름 일부 ...] [--source] [-j 4]

보통은 묶은 파일로 돌리고, --source면 묶지 않은 소스로 돌린다.
"""
import argparse
import concurrent.futures
import pathlib
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE / "real"), str(HERE.parent)]
import build
import harness


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def run(case):
    began = time.monotonic()
    result = unittest.TestResult()
    case.run(result)
    problems = [text for _, text in result.failures + result.errors]
    state = "실패" if problems else "건너뜀" if result.skipped else "통과"
    why = "".join("  (%s)" % reason for _, reason in result.skipped)
    print("%s %5.1f초  %s%s" % (state, time.monotonic() - began, case.id(), why), flush=True)
    return case.id(), problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    parser.add_argument("--source", action="store_true")
    parser.add_argument("-j", type=int, default=4)
    options = parser.parse_args()
    # 하위 폴더는 패키지가 아니라서 따로 찾는다.
    found = [c for folder in (HERE, HERE / "real") for c in cases(unittest.TestLoader().discover(str(folder)))
             if not options.names or any(n in c.id() for n in options.names)]
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ccd-build-") as temp:
        harness.PROGRAM = HERE.parent / "src" if options.source else build.build(temp + "/ccdesk")
        with concurrent.futures.ThreadPoolExecutor(options.j) as pool:
            results = list(pool.map(run, found))
    failed = [(name, p) for name, p in results if p]
    for name, problems in failed:
        print("\n=== " + name + "\n" + "\n".join(problems))
    print("\n%d개 중 %d개 실패, %.1f초" % (len(results), len(failed), time.monotonic() - began))
    sys.exit(bool(failed) or not results)


if __name__ == "__main__":
    main()
