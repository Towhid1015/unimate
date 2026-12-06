# Sources

Everything UniMate answers from comes from the official website of International Islamic University
Chittagong (iiuc.ac.bd). `fetch_sources.py` downloads each page into `text/<id>.md` (one `## ` heading per
section, so answers can cite the section) and turns the curriculum tables into `catalog/cse_courses.json`.
`ingest.py` reads the table below: add a row and a matching `text/<id>.md` to add a document.

| id | title | url | about |
|---|---|---|---|
| CURRICULUM | B.Sc. in CSE: program, grading and semester-wise courses | https://web.iiuc.ac.bd/program/cse | Duration, grading, GPA rules, fees, and every course of semesters 1 to 8 with credits and prerequisites |
| RULES | Rules and Regulations on Registration and Examination | https://portal.iiuc.ac.bd/iqac/rules-regulations | Workload (credit limit by GPA), registration restrictions, add/drop, withdrawal, attendance, special exams, grade improvement, grading, re-admission, dismissal, graduation, credit transfer |
| CREDIT_TRANSFER | Credit Transfer Information | https://web.iiuc.ac.bd/program/credit-transfer | How to transfer credit from another university to IIUC |
| FEES_WAIVER | Payment of tuition fees, waiver policy and scholarships | https://web.iiuc.ac.bd/program/financial-info | Fee payment rules and tuition-fee waivers |

## Notes on the data

- **RULES** was approved in the 192nd Syndicate (5 April 2016). The official page returned HTTP 500 when it
  was fetched on 2026-12-04, so the text is the Internet Archive copy of that page from 5 October 2025. Part B
  (procedures for teachers and officers) is left out, except its section 15 (admission and credit transfer).
- **FEES_WAIVER** leaves out the bank account numbers, the staff contact list and an empty fee template.
- **Course catalog**: the curriculum page does not mark which 8th-semester courses are electives or how many
  to take. UniMate treats CSE-4805, CSE-4822 and MGT-3601 as required and takes 12 elective credit hours from
  the page's own summary (99 CH of CSE courses minus 87 CH of required CSE courses). The listed courses add up
  to 166 CH where the page says 163 CH; URED-2305 Comparative Religion (3 CH) is the course the page's summaries
  leave out, so it is kept but not counted, and the degree is 163 CH. See `notes` in `catalog/cse_courses.json`, and confirm with the
  department before relying on the elective count.
