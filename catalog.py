"""The course catalog and the academic rules, as plain code. No model is involved here, so every number the
agent reports (prerequisites, credits, CGPA, load limit, plan violations) is computed, not generated.

    check_prerequisites(record, courses)    can the student take these courses now?
    calculate_credits(record)               earned / remaining credits per category, CGPA, next load limit
    make_plan(record, ...)                  a semester-by-semester plan to graduation
    verify_plan(record, plan)               every rule a plan breaks, with the handbook section

A `record` is the student's academic record: {"grades": {code: letter}, "last_gpa": float | None,
"admitted": "Autumn 2022" | None}. Rule references ("RULES 3.3") point at sections of sources/text/RULES.md.
"""
import json
import re
from functools import lru_cache

import config

REF = {
    "workload": "RULES 3.3",
    "restriction": "RULES 3.4",
    "min_load": "RULES 3.7",
    "improvement": "RULES 5.3",
    "grading": "RULES 7.1",
    "outgoing": "RULES 13.1",
    "graduation": "CURRICULUM (Grading: minimum CGPA 2.50 for the degree); RULES 8.1.3 (2.00 if admitted before Autumn 2017)",
    "duration": "RULES 8.1.5",
    "prerequisite": "CURRICULUM (Prerequisite column)",
}
CATEGORY_NAMES = {
    "university_requirement": "University requirement & general education",
    "interdisciplinary": "Interdisciplinary (accounting, economics, management)",
    "math_stat": "Mathematics & statistics",
    "basic_science": "Basic science (physics, chemistry)",
    "other_engineering": "Other engineering (EEE, ME)",
    "cse_core": "CSE core",
    "cse_elective": "CSE electives",
    "fieldwork_project_viva": "Field work, project/thesis, general viva",
}
NOT_REQUIRED = {"cse_elective", "not_counted"}   # not every course of these is needed for the degree
NOT_IN_LOAD = {"project", "viva"}      # 3.3 N.B.: project and viva-voce are not counted in the workload


@lru_cache
def catalog() -> dict:
    return json.loads(config.CATALOG.read_text(encoding="utf-8"))


@lru_cache
def courses() -> dict[str, dict]:
    return {c["code"]: c for c in catalog()["courses"]}


def normalize(code: str) -> str:
    """'cse 2321', 'CSE2321', 'cse-2321' -> 'CSE-2321'."""
    m = re.fullmatch(r"\s*([A-Za-z]{2,5})\s*-?\s*(\d{4})\s*", code or "")
    return f"{m.group(1).upper()}-{m.group(2)}" if m else (code or "").strip().upper()


def find(text: str) -> list[str]:
    """Every known course code mentioned in a text."""
    found = [normalize(m) for m in re.findall(r"\b[A-Za-z]{2,5}\s*-?\s*\d{4}\b", text or "")]
    return list(dict.fromkeys(c for c in found if c in courses()))


# ── the student's record ─────────────────────────────────────────────────────

def passed(record: dict) -> set[str]:
    return {c for c, g in (record.get("grades") or {}).items() if g in config.GRADE_POINTS and g not in config.FAILED}


def failed(record: dict) -> set[str]:
    return {c for c, g in (record.get("grades") or {}).items() if g in config.FAILED}


def cgpa(record: dict) -> float | None:
    """7.3: grade points over credit hours attempted (F, X and Y count as attempted with 0 points; W does not)."""
    points = hours = 0.0
    for code, grade in (record.get("grades") or {}).items():
        if code in courses() and grade in config.GRADE_POINTS:
            points += config.GRADE_POINTS[grade] * courses()[code]["credits"]
            hours += courses()[code]["credits"]
    return round(points / hours, 2) if hours else None


def admitted_2017_or_later(record: dict) -> bool:
    """The graduation CGPA is 2.50 for students admitted in Autumn 2017 and later, 2.00 before (7.1, 8.1.3)."""
    m = re.search(r"(spring|summer|autumn|fall)?\s*(\d{4})", (record.get("admitted") or "").lower())
    if not m:
        return True                    # unknown: the stricter, current rule
    season, year = m.group(1) or "autumn", int(m.group(2))
    return year > 2017 or (year == 2017 and season in ("autumn", "fall"))


def graduation_cgpa(record: dict) -> float:
    return 2.50 if admitted_2017_or_later(record) else 2.00


def max_load(gpa: float | None) -> dict:
    """3.3, FSE column: the most credit hours a student may register, from the previous semester's GPA."""
    if gpa is None:
        return {"max_credits": 20, "gpa": None, "ref": REF["workload"],
                "note": "no previous-semester GPA in the record, so 20 CH (the 2.00 to 2.25 band) is assumed"}
    ceiling = None
    for floor, limit in config.WORKLOAD_FSE:
        if gpa >= floor:
            band = (f"GPA {floor:.2f} or above" if ceiling is None else f"GPA below {ceiling:.2f}" if floor == 0
                    else f"GPA {floor:.2f} to less than {ceiling:.2f}")
            return {"max_credits": limit, "gpa": gpa, "band": band, "ref": REF["workload"]}
        ceiling = floor
    return {"max_credits": config.WORKLOAD_FSE[-1][1], "gpa": gpa, "ref": REF["workload"]}


def load_of(codes: list[str], record: dict) -> float:
    """Credit hours that count toward the workload: not the project, the viva, or improvement retakes."""
    done = passed(record)
    return sum(courses()[c]["credits"] for c in codes
               if c in courses() and courses()[c]["kind"] not in NOT_IN_LOAD and c not in done)


def lab_of(code: str) -> str | None:
    """The lab that goes with a theory course: CSE-3631 -> CSE-3632, when the catalog has it."""
    prefix, number = code.split("-")
    lab = f"{prefix}-{int(number) + 1:04d}"
    return lab if lab in courses() and courses()[lab]["kind"] == "lab" and courses()[code]["kind"] == "theory" else None


# ── 1. check_prerequisites ───────────────────────────────────────────────────

def restriction(code: str, done: set[str]) -> str | None:
    """3.4: 5th-semester courses need every 1st and 2nd semester course passed; 7th-semester courses need every
    3rd and 4th semester course passed. Returns why a course is blocked, or None."""
    sem = courses()[code]["semester"]
    for needed_for, block in ((5, (1, 2)), (7, (3, 4))):
        if sem >= needed_for:
            missing = sorted(c for c, x in courses().items() if x["semester"] in block and x["category"] not in NOT_REQUIRED
                             and c not in done)
            if missing:
                return (f"semester-{sem} course, but {len(missing)} course(s) of semesters {block[0]} and {block[1]} "
                        f"are not passed yet ({', '.join(missing[:6])}{'...' if len(missing) > 6 else ''})")
    return None


def check_prerequisites(record: dict, codes: list[str]) -> dict:
    done, results = passed(record), []
    for raw in codes:
        code = normalize(raw)
        c = courses().get(code)
        if not c:
            results.append({"course": code, "eligible": False, "reason": "not a course in the IIUC CSE curriculum"})
            continue
        prereqs = [{"course": p, "title": courses().get(p, {}).get("title"),
                    "status": "passed" if p in done else ("not in the curriculum" if p not in courses() else "missing")}
                   for p in c["prerequisites"]]
        missing = [p["course"] for p in prereqs if p["status"] == "missing"]
        unknown = [p["course"] for p in prereqs if p["status"] == "not in the curriculum"]
        blocked = restriction(code, done)
        grade = (record.get("grades") or {}).get(code)
        item = {"course": code, "title": c["title"], "credits": c["credits"], "semester": c["semester"],
                "prerequisites": prereqs, "ref": REF["prerequisite"]}
        if code in done:
            ok = grade in config.IMPROVABLE
            item.update(eligible=ok, reason=(f"already passed with {grade}; it may be retaken once for improvement "
                        f"({REF['improvement']})" if ok else f"already passed with {grade}; only B- or below can be improved ({REF['improvement']})"))
        elif missing:
            item.update(eligible=False, reason=f"prerequisite not passed: {', '.join(missing)}")
        elif blocked:
            item.update(eligible=False, reason=f"{blocked} ({REF['restriction']})")
        else:
            item.update(eligible=True, reason="retake: the course was failed before" if code in failed(record)
                        else "all prerequisites passed" if prereqs else "no prerequisite")
        if unknown:
            item["warning"] = f"prerequisite {', '.join(unknown)} is listed on the curriculum page but is not a course there; ask the department"
        results.append(item)
    return {"results": results}


def eligible_now(record: dict) -> list[str]:
    """Courses the student may register for next semester (not passed, prerequisites and 3.4 satisfied)."""
    done = passed(record)
    return [code for code, c in courses().items() if code not in done
            and all(p in done for p in c["prerequisites"] if p in courses()) and not restriction(code, done)]


# ── 2. calculate_credits ─────────────────────────────────────────────────────

def calculate_credits(record: dict) -> dict:
    done = passed(record)
    need_elective = catalog()["elective_credits_required"]
    by_cat = {}
    for key, name in CATEGORY_NAMES.items():
        members = [c for c in courses().values() if c["category"] == key]
        earned = sum(c["credits"] for c in members if c["code"] in done)
        if key == "cse_elective":
            required, remaining_courses = need_elective, []
        else:
            required = sum(c["credits"] for c in members)
            remaining_courses = [c["code"] for c in members if c["code"] not in done]
        by_cat[key] = {"name": name, "earned": earned, "required": required,
                       "remaining": max(0.0, required - earned), "remaining_courses": remaining_courses}
    earned_total = sum(courses()[c]["credits"] for c in done if c in courses() and courses()[c]["category"] != "not_counted")
    remaining_total = sum(v["remaining"] for v in by_cat.values())
    gpa_now, grad = cgpa(record), graduation_cgpa(record)
    return {
        "earned_credits": earned_total,
        "remaining_credits": remaining_total,
        "required_credits": sum(v["required"] for v in by_cat.values()),
        "program_total_on_page": catalog()["total_credits"],
        "by_category": by_cat,
        "cgpa": gpa_now,
        "graduation_cgpa_needed": grad,
        "graduation_cgpa_ref": REF["graduation"],
        "courses_to_retake": sorted(failed(record) - done),
        "next_semester_load": max_load(record.get("last_gpa")),
        "can_graduate_now": remaining_total == 0 and gpa_now is not None and gpa_now >= grad,
        "note": catalog()["notes"][3],
    }


# ── 3. make_plan ─────────────────────────────────────────────────────────────

def remaining_required(record: dict) -> list[str]:
    done = passed(record)
    return [c for c, x in courses().items() if x["category"] not in NOT_REQUIRED and c not in done]


def choose_electives(record: dict, preferred: list[str]) -> list[str]:
    """Elective theory courses (with their labs) until the elective credits are covered; the student's choices first."""
    done = passed(record)
    need = catalog()["elective_credits_required"] - sum(courses()[c]["credits"] for c in done
                                                       if courses().get(c, {}).get("category") == "cse_elective")
    theory = [c for c, x in courses().items() if x["category"] == "cse_elective" and x["kind"] == "theory"]
    order = [normalize(p) for p in preferred if normalize(p) in theory] + [c for c in theory if c not in preferred]
    chosen = []
    for code in order:
        if need <= 0:
            break
        if code in done:
            continue
        for c in (code, lab_of(code)):
            if c and c not in done and c not in chosen:
                chosen.append(c)
                need -= courses()[c]["credits"]
    return chosen


def make_plan(record: dict, semesters: int = 8, max_credits: float | None = None,
              include: list[str] | None = None, electives: list[str] | None = None,
              start_term: str | None = None) -> dict:
    """Greedy, rule-aware planning: each semester takes the earliest-semester courses whose prerequisites are
    passed (or planned in an earlier semester), failed courses first, theory with its lab, within the load
    limit. The final semester may take 6 extra CH (outgoing student, 13.1)."""
    limit = max_load(record.get("last_gpa"))["max_credits"]
    if max_credits:
        limit = min(limit, max_credits)
    todo = remaining_required(record) + choose_electives(record, electives or [])
    wanted = [normalize(c) for c in include or [] if normalize(c) in courses()]
    todo += [c for c in wanted if c not in todo and c not in passed(record)]
    retake = failed(record)
    done = set(passed(record))
    plan, terms = [], term_names(start_term, semesters)
    for i in range(semesters):
        if not todo:
            break
        ready = [c for c in todo if all(p in done for p in courses()[c]["prerequisites"] if p in courses())
                 and not restriction(c, done)]
        # The project runs in the last two semesters and the general viva comes last: hold them back until the
        # rest of the plan is that close to the end (the rules allow them earlier, but no advisor would).
        rest = load_of([c for c in todo if courses()[c]["kind"] not in NOT_IN_LOAD], record)
        ready = [c for c in ready if courses()[c]["kind"] != "project" or rest <= 2 * limit]
        ready = [c for c in ready if courses()[c]["kind"] != "viva"
                 or all(x in ready for x in todo if courses()[x]["kind"] not in NOT_IN_LOAD) and rest <= limit + config.OUTGOING_EXTRA_CH]
        ready.sort(key=lambda c: (c not in retake, c not in wanted, courses()[c]["semester"], c))
        last = load_of(todo, record) <= limit + config.OUTGOING_EXTRA_CH and all(
            c in ready for c in todo)
        cap = limit + (config.OUTGOING_EXTRA_CH if last else 0)
        take, load = [], 0.0
        for code in ready:
            if code in take:
                continue
            group = [code] + [l for l in [lab_of(code)] if l and l in ready and l not in take]
            extra = load_of(group, record)
            if load + extra <= cap:
                take += group
                load += extra
        if not take:
            break
        plan.append({"term": terms[i], "courses": take, "load_credits": load,
                     "total_credits": sum(courses()[c]["credits"] for c in take)})
        done |= set(take)
        todo = [c for c in todo if c not in take]
    return {"plan": plan, "unplanned": todo, "load_limit": limit, "load_ref": REF["workload"],
            "electives_chosen": [c for c in choose_electives(record, electives or []) if courses()[c]["kind"] == "theory"],
            "assumes": "the same load limit every semester (it really depends on each semester's GPA) and that "
                       "every course is offered every semester"}


def term_names(start: str | None, n: int) -> list[str]:
    """['Spring 2027', 'Autumn 2027', ...] from a start term, else 'Semester 1', 'Semester 2', ..."""
    m = re.search(r"(spring|autumn|fall)\s*(\d{4})", (start or "").lower())
    if not m:
        return [f"Semester {i + 1}" for i in range(n)]
    season, year, out = ("Spring" if m.group(1) == "spring" else "Autumn"), int(m.group(2)), []
    for _ in range(n):
        out.append(f"{season} {year}")
        season, year = ("Autumn", year) if season == "Spring" else ("Spring", year + 1)
    return out


# ── 4. verify_plan ───────────────────────────────────────────────────────────

def verify_plan(record: dict, plan: list[dict]) -> dict:
    """Check a plan ([{"term": str, "courses": [codes]}, ...], in order) against every rule UniMate knows.
    A violation breaks a rule; a warning is worth telling the student but is allowed."""
    violations, warnings, loads = [], [], []
    done = set(passed(record))
    grades = record.get("grades") or {}
    limit = max_load(record.get("last_gpa"))["max_credits"]
    seen: dict[str, str] = {}
    planned_all = {normalize(c) for s in plan for c in s.get("courses", [])}
    finishes = not (set(remaining_required(record)) - planned_all)

    def bad(term, course, rule, message):
        violations.append({"term": term, "course": course, "rule": rule, "message": message})

    for i, sem in enumerate(plan):
        term = sem.get("term") or f"Semester {i + 1}"
        codes = [normalize(c) for c in sem.get("courses", [])]
        improvements = 0
        for code in codes:
            c = courses().get(code)
            if not c:
                bad(term, code, REF["prerequisite"], f"{code} is not a course in the IIUC CSE curriculum")
                continue
            if code in seen:
                bad(term, code, "duplicate", f"{code} is already planned in {seen[code]}")
                continue
            seen[code] = term
            if code in passed(record):
                if grades.get(code) in config.IMPROVABLE:
                    improvements += 1
                else:
                    bad(term, code, REF["improvement"],
                        f"{code} was passed with {grades.get(code)}; only B- or below may be retaken for improvement")
                continue
            missing = [p for p in c["prerequisites"] if p in courses() and p not in done]
            if missing:
                bad(term, code, REF["prerequisite"],
                    f"{code} needs {', '.join(missing)} passed in an earlier semester")
            elif why := restriction(code, done):
                bad(term, code, REF["restriction"], f"{code}: {why}")
            if [p for p in c["prerequisites"] if p not in courses()]:
                warnings.append({"term": term, "course": code, "message":
                                 f"{code} lists {', '.join(p for p in c['prerequisites'] if p not in courses())} as a "
                                 "prerequisite, which is not in the curriculum; ask the department"})
        if improvements > config.MAX_IMPROVEMENTS:
            bad(term, None, REF["improvement"], f"{improvements} improvement retakes; at most {config.MAX_IMPROVEMENTS} per semester")
        load = load_of(codes, record)
        last = i == len(plan) - 1 and finishes
        cap = limit + (config.OUTGOING_EXTRA_CH if last else 0)
        if load > cap:
            bad(term, None, REF["outgoing"] if last else REF["workload"],
                f"{load:g} CH counted toward the workload; the limit is {cap:g} CH"
                + (" (including 6 extra CH for an outgoing student)" if last else f" for a previous GPA of {record.get('last_gpa')}"))
        if load < config.MIN_LOAD_CH and not last and codes:
            warnings.append({"term": term, "course": None, "message":
                             f"only {load:g} CH; a load below {config.MIN_LOAD_CH} CH is not allowed after withdrawal ({REF['min_load']})"})
        loads.append({"term": term, "load_credits": load, "limit": cap})
        done |= set(codes)
    if len(plan) + int(record.get("semesters_done") or 0) > config.MAX_SEMESTERS:
        warnings.append({"term": None, "course": None, "message":
                         f"the plan goes past {config.MAX_SEMESTERS} semesters, the maximum duration ({REF['duration']})"})
    left = [c for c in remaining_required(record) if c not in done]
    return {"ok": not violations, "violations": violations, "warnings": warnings, "loads": loads,
            "completes_required_courses": not left, "still_missing": left}
