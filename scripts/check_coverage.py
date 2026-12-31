"""Per-module line coverage gate (brief 7). Reads .coverage; fails under the threshold.

Usage: python scripts/check_coverage.py [threshold]
"""
import sys

import coverage

THRESHOLD = float(sys.argv[1]) if len(sys.argv) > 1 else 85.0
GROUPS = {
    "core": "sara/core/",
    "class_library": "sara/modules/class_library/",
    "work_order_rules": "sara/modules/work_order_rules/",
    "rounds": "sara/modules/rounds/",
    "returns": "sara/modules/returns/",
    "pricing": "sara/modules/pricing/",
    "quotes": "sara/modules/quotes/",
    "billing": "sara/modules/billing/",
    "reports": "sara/modules/reports/",
    "customer_reports": "sara/modules/customer_reports/",
    "register_import": "sara/modules/register_import/",
    "completed_import": "sara/modules/completed_import/",
    "demo": "sara/demo/",
}


def main() -> int:
    cov = coverage.Coverage()
    cov.load()
    data = cov.get_data()
    failed = False
    for name, prefix in GROUPS.items():
        statements = covered = 0
        for path in data.measured_files():
            rel = path.split("/sara/", 1)[-1]
            rel = "sara/" + rel if "/sara/" in path else path
            if prefix not in rel or "/tests/" in rel or "/migrations/" in rel or rel.endswith("/tests.py"):
                continue
            _, stmts, _, missing, _ = cov.analysis2(path)
            statements += len(stmts)
            covered += len(stmts) - len(missing)
        pct = 100.0 if statements == 0 else 100.0 * covered / statements
        flag = "ok" if pct >= THRESHOLD else "FAIL"
        failed |= pct < THRESHOLD
        print(f"{name:18s} {pct:6.1f}%  ({covered}/{statements})  {flag}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
