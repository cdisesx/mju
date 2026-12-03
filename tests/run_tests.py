from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acceptance import AcceptanceTests


def test_id(test):
    return test._testMethodName.replace("test_", "")[:3]


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AcceptanceTests)
    expected = {f"L{i:02d}" for i in range(1,7)} | {f"F{i:02d}" for i in range(1,17)} | {f"R{i:02d}" for i in range(1,13)} | {f"T{i:02d}" for i in range(1,38)} | {f"S{i:02d}" for i in range(1,6)} | {f"C{i:02d}" for i in range(1,16)}
    actual = {test_id(t) for t in suite}
    if actual != expected:
        print(json.dumps({"status":"fail","missing":sorted(expected-actual),"extra":sorted(actual-expected)}, ensure_ascii=False))
        return 2
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    report = {"status":"pass" if result.wasSuccessful() else "fail","total":len(actual),"run":result.testsRun,
              "passed":result.testsRun-len(result.failures)-len(result.errors),"failures":len(result.failures),"errors":len(result.errors),
              "failed_tests":[test_id(t) for t,_ in result.failures+result.errors],
              "groups":{prefix:len([x for x in actual if x.startswith(prefix)]) for prefix in ("L","F","R","T","S","C")}}
    out = ROOT / "reports" / "test-results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
