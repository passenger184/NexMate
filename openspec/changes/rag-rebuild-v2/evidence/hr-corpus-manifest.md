# HR v16 corpus manifest

The original public crawl only ingested `/erpnext/` and `/framework/`; the
official Frappe HR v16 space lives at `https://docs.frappe.io/hr/`. These 12
pages were fetched on 2026-12-07 into `data/raw_docs/hr/` (gitignored) with the
existing polite markdown-alternate fetch: `GET {url}.md`, 0.5 s delay, up to 3
retries, `User-Agent: erpnext-ai-copilot-ingest/0.1`. Re-fetch command:

```bash
/home/nexmate/.venvs/erpnext-ai-cuda/bin/python - <<'PY'
import time, requests
from pathlib import Path
RAW = Path("data/raw_docs")
for slug in ["employee","attendance","leave-application","leave-policy",
             "payroll-entry","salary-slip","appraisal","shift-assignment",
             "expense-claim","employee-onboarding","employee-separation",
             "holiday-list"]:
    url = f"https://docs.frappe.io/hr/{slug}"
    dest = RAW / "hr" / (slug + ".md")
    if dest.is_file():
        continue
    r = requests.get(url + ".md", timeout=60)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(r.text, encoding="utf-8")
    time.sleep(0.5)
PY
```

| URL | Cached file | sha256 |
|---|---|---|
| https://docs.frappe.io/hr/employee | hr/employee.md | 25b0a57dc8775b1f07bcb78c76eca0d453349f1e97fd4c7e3eb511cf6e5d6020 |
| https://docs.frappe.io/hr/attendance | hr/attendance.md | e45b9fdbad31affcf31dfde24993d12ee1dd41e7c045c0e6200e61d2e887d04c |
| https://docs.frappe.io/hr/leave-application | hr/leave-application.md | e063bb49be69cc6c162ffeaabd097f0e411936ebd7dc569d5e41a74f0ef35304 |
| https://docs.frappe.io/hr/leave-policy | hr/leave-policy.md | a67f88883710b52e3aa3a1750d6e937e16b0ae12a00e4bd3afef3806203ddce8 |
| https://docs.frappe.io/hr/payroll-entry | hr/payroll-entry.md | dead474acefcf086da77691d5e5f7adaf8fdf17fb3bc490548ff1f5866578ebd |
| https://docs.frappe.io/hr/salary-slip | hr/salary-slip.md | 558a46d8e7a3ce9d57c269c1b81cb5279ef12ac356622d63f2365b543bd11f4f |
| https://docs.frappe.io/hr/appraisal | hr/appraisal.md | a4379893d73204a8261109d779d9e0de42040d895cc6deb1282d199283417638 |
| https://docs.frappe.io/hr/shift-assignment | hr/shift-assignment.md | 28a37af91ebb85df553cc13ecb60bb42fdd2807a382cea2d0e548143618b20a4 |
| https://docs.frappe.io/hr/expense-claim | hr/expense-claim.md | fb273f4ca198454f8871ce4699b6c83bf48fa6c551656c5cb73d16edeeab4c14 |
| https://docs.frappe.io/hr/employee-onboarding | hr/employee-onboarding.md | 78c77601188fe3a100e6b11f331dc731f957841d580577391f3d50cace6932ab |
| https://docs.frappe.io/hr/employee-separation | hr/employee-separation.md | e280469d4d86ed8cc1c8c3929e4b59a8fc53d33dcfb33582db8db83b12df944c |
| https://docs.frappe.io/hr/holiday-list | hr/holiday-list.md | a0106a4d1135f64895acaf764765977ea83b26b16d244871863089569286c03e |

All 12 are v16 Frappe HR documentation (none is a versioned subtree). A
fresh crawl must include `/hr/` in its space list so these pages are
reproducible (Phase 2 task 2.5).
