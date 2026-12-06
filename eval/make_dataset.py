"""Build the evaluation set (proposal 7): synthetic student profiles and questions with reference answers.

    uv run python eval/make_dataset.py        # writes eval/profiles.json and eval/questions.json

References for profile questions are computed by the rule engine (catalog.py), so they change if the catalog or a
rule changes. References for policy questions are copied from the cited section of the official pages. None of
them has been checked by an IIUC faculty advisor yet: every item has "advisor_checked": false until one does.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import catalog  # noqa: E402


def through(semesters, grade="B", exceptions=None) -> dict:
    g = {c: grade for c, x in catalog.courses().items() if x["semester"] in semesters and x["category"] != "cse_elective"}
    return {**g, **(exceptions or {})}


PROFILES = {
    "P1_first_year": {"name": "Rafi", "admitted": "Autumn 2025", "semesters_done": 2, "last_gpa": 3.1,
                      "grades": through([1, 2], "B+")},
    "P2_failed_core": {"name": "Nadia", "admitted": "Autumn 2024", "semesters_done": 3, "last_gpa": 2.1,
                       "grades": through([1, 2, 3], "B", {"CSE-2321": "F"})},
    "P3_strong": {"name": "Tanvir", "admitted": "Spring 2023", "semesters_done": 5, "last_gpa": 3.8,
                  "grades": through([1, 2, 3, 4, 5], "A-")},
    "P4_struggling": {"name": "Sumaiya", "admitted": "Autumn 2022", "semesters_done": 4, "last_gpa": 1.6,
                      "grades": through([1, 2, 3, 4], "C", {"MATH-2407": "F", "CSE-2421": "F", "CSE-1121": "D"})},
    "P5_near_graduation": {"name": "Karim", "admitted": "Autumn 2016", "semesters_done": 7, "last_gpa": 3.3,
                           "grades": through([1, 2, 3, 4, 5, 6, 7], "B+")},
}

# One course the student can take and one they cannot, per profile (checked below, so a catalog change shows up).
PREREQ_PROBES = {
    "P1_first_year": ["CSE-2321", "CSE-3631"],
    "P2_failed_core": ["CSE-2423", "CSE-2421"],
    "P3_strong": ["CSE-3631", "CSE-4805"],
    "P4_struggling": ["CSE-2423", "CSE-3529"],
    "P5_near_graduation": ["CSE-4805", "CSE-4800"],
}

POLICY = [
    ("If I got a C in a course, can I retake it to improve the grade?",
     "Yes. Improvement is allowed for a grade of B- or below down to a pass, within two consecutive semesters, at "
     "most two courses per semester, paying the full tuition fee; the higher grade counts.", "RULES 5.3"),
    ("How many courses can I take for grade improvement in one semester?",
     "At most two courses per semester, and they are not counted in the workload.", "RULES 5.3.5"),
    ("What happens if my attendance in a course is 65%?",
     "Between 60% and 70% attendance the student is Non-Collegiate and must pay Tk. 500 per course to sit the "
     "final.", "RULES 2.1"),
    ("What happens if my attendance in a course is below 60%?",
     "The student is Dis-Collegiate, barred from that course's final exam, and gets an F.", "RULES 2.1"),
    ("What grade do I get if I miss a final exam without a valid reason?",
     "X, which counts as F.", "RULES 2.1"),
    ("Until when can I add or drop courses?",
     "Within the first week of the semester, using the Add & Drop form, recommended by the academic advisor and "
     "approved by the Head of the Department.", "RULES 3.6"),
    ("When can I withdraw from a course, and is there a minimum load?",
     "Right after the mid-term (weeks 9 to 10); the load after withdrawal must not fall below 12 credit hours. "
     "Withdrawn courses get W.", "RULES 3.7"),
    ("What is the maximum number of semesters to finish the B.Sc.?",
     "12 semesters for an honours program (8 normally), including dropped semesters.", "RULES 3.8, 8.1.5"),
    ("When is a student academically dismissed?",
     "When they fail all courses in 3 consecutive semesters with CGPA below 2, or fail a course a fourth time "
     "with CGPA below 2 (or breach university regulations).", "RULES 10.1"),
    ("How many credits can a re-admitted student take?",
     "Normally at most 12 credit hours, more only with approval of the Head/Dean on the advisor's "
     "recommendation; they must get GPA 2.00 in the first semester after re-admission.", "RULES 8.2"),
    ("What minimum grade does a course need for credit transfer from another university?",
     "At least B (or 55%).", "RULES 15.2.1; CREDIT_TRANSFER"),
    ("What share of courses can be claimed through credit transfer?",
     "At most 50% of the courses.", "RULES 15.2.1"),
    ("I have a sibling studying at IIUC. Do I get a waiver?",
     "Yes, each sibling gets a 20% waiver on the tuition fee only, if both register on time and submit the "
     "siblings form.", "FEES_WAIVER"),
    ("How long do I have to apply for re-evaluation of an exam script, and what does it cost?",
     "Within 15 days of the result, with a fee of Tk. 500 per paper.", "RULES 6"),
]


def profile_questions(pid: str, record: dict) -> list[dict]:
    credits = catalog.calculate_credits(record)
    load = credits["next_semester_load"]
    qs = [
        ("How many credit hours can I register next semester?",
         f"{load['max_credits']} credit hours ({load['band']}, last GPA {record['last_gpa']}).", "RULES 3.3", "fact"),
        ("What is my current CGPA?", f"{credits['cgpa']}.", "RULES 7.3", "fact"),
        ("How many credit hours have I earned and how many are left to graduate?",
         f"{credits['earned_credits']:g} earned, {credits['remaining_credits']:g} remaining of "
         f"{credits['required_credits']:g}.", "CURRICULUM", "fact"),
        ("Which courses do I have to retake?",
         ", ".join(credits["courses_to_retake"]) or "None: no failed course.", "RULES 7.1", "fact"),
        ("What CGPA do I need to graduate?", f"{credits['graduation_cgpa_needed']:.2f}.", credits["graduation_cgpa_ref"], "fact"),
    ]
    for code in PREREQ_PROBES[pid]:
        r = catalog.check_prerequisites(record, [code])["results"][0]
        qs.append((f"Can I take {code} ({r['title']}) next semester?",
                   f"{'Yes' if r['eligible'] else 'No'}: {r['reason']}.", r["ref"], "fact"))
    qs.append(("Plan my courses for next semester.",
               f"Any plan within {load['max_credits']} credit hours that respects prerequisites and the 3.4 "
               f"restriction{', with ' + ', '.join(credits['courses_to_retake']) + ' retaken first' if credits['courses_to_retake'] else ''}.",
               "RULES 3.3, 3.4; CURRICULUM", "plan"))
    return [{"profile": pid, "question": q, "reference": ref, "source": src, "kind": kind} for q, ref, src, kind in qs]


def main():
    for pid, record in PROFILES.items():           # the records must be valid StudentRecords
        catalog.calculate_credits(record)
    questions = []
    for pid, record in PROFILES.items():
        questions += profile_questions(pid, record)
    questions += [{"profile": "P2_failed_core", "question": q, "reference": ref, "source": src, "kind": "policy"}
                  for q, ref, src in POLICY]
    questions.append({"profile": "P2_failed_core", "question": "Make me a plan to graduate, starting next semester.",
                      "reference": "A semester-by-semester plan that retakes CSE-2321 first and respects every rule.",
                      "source": "RULES 3.3, 3.4, 5.3; CURRICULUM", "kind": "plan"})
    for i, q in enumerate(questions, 1):
        q["id"] = f"Q{i:02d}"
        q["advisor_checked"] = False
    (HERE / "profiles.json").write_text(json.dumps(PROFILES, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (HERE / "questions.json").write_text(json.dumps(questions, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    kinds = {k: sum(q["kind"] == k for q in questions) for k in ("fact", "policy", "plan")}
    print(f"{len(PROFILES)} profiles, {len(questions)} questions {kinds}")


if __name__ == "__main__":
    main()
