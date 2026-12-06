"""Download the official IIUC pages UniMate answers from, and build the course catalog.

    uv run python fetch_sources.py          download every page in SOURCES, rewrite sources/text and the catalog
    uv run python fetch_sources.py RULES    one page only

Each page becomes sources/text/<id>.md: Markdown with one "## " heading per section, so a citation can name the
section. The CSE curriculum page also becomes sources/catalog/cse_courses.json (every course, its credits and
prerequisites), which the prerequisite checker, credit calculator and planner read.

If the official URL fails (the IQAC rules page sometimes returns HTTP 500), the Internet Archive copy of that same
iiuc.ac.bd page is used instead, and the file says so.
"""
import json
import re
import sys
from html.parser import HTMLParser

import httpx

import config

SOURCES = {
    "CURRICULUM": {
        "title": "B.Sc. in CSE: program, grading and semester-wise courses",
        "urls": ["https://web.iiuc.ac.bd/program/cse"],
        "start": "Mission", "end": "Copyright", "short_headings": True,
    },
    "RULES": {
        "title": "Rules and Regulations on Registration and Examination (Appendix I, 192nd Syndicate, 2016)",
        "urls": ["https://portal.iiuc.ac.bd/iqac/rules-regulations",
                 "https://web.archive.org/web/20251005130204/https://portal.iiuc.ac.bd/iqac/rules-regulations"],
        "start": "Appendix I", "end": "Admission\n",
        # Part B is for teachers and officers (question setting, invigilation...), except its section 15.
        "drop": ("PART-B", "15. Admission and Credit Transfer"),
    },
    "CREDIT_TRANSFER": {
        "title": "Credit Transfer Information",
        "urls": ["https://web.iiuc.ac.bd/program/credit-transfer"],
        "start": "Information about Credit Transfer to IIUC", "end": "Copyright", "short_headings": True,
    },
    "FEES_WAIVER": {
        "title": "Payment of tuition fees, waiver policy and scholarships",
        "urls": ["https://web.iiuc.ac.bd/program/financial-info"],
        # The rest of the page is an empty fee template ("Tk. XXXXX") and foreign-student admission.
        "start": "Payment of Tuition Fees", "end": "Program Wise Fees and Charges", "short_headings": True,
        # Bank account numbers and staff phone numbers are not advising material.
        "drop": ("Payment Instruction", "Finincial Assistance and Waiver Policy"),
    },
}

# 8th-semester courses that every student takes. The page lists them together with the electives without
# marking which is which; these three are the ones the page's category summary counts as required
# (ethics, the general viva, and Industrial Management in the interdisciplinary 6 CH).
REQUIRED_8TH = {"CSE-4805", "CSE-4822", "MGT-3601"}
CSE_COURSES_CH = 99        # "Computer Science and Engineering Courses" in the page's Summary of Courses
# Listed on the page but outside its 163 CH: the Summary of Courses gives university requirements 13 CH (the rows
# add up to 16), and semester 3 has 10 courses / 21 CH in the semester summary (11 / 24 listed). The one 3-CH
# university course in semester 3 is Comparative Religion.
NOT_COUNTED = {"URED-2305"}


# ── HTML -> Markdown ─────────────────────────────────────────────────────────

class ToMarkdown(HTMLParser):
    """A small converter: paragraphs, headings, list items, bold, and tables as Markdown tables."""

    BLOCK = {"p", "div", "section", "br", "hr", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "tr", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.rows: list[list[str]] = []
        self.in_table = 0
        self.spans: dict[int, list] = {}      # column -> [text, rows still to fill] for rowspan cells
        self.span = 1

    def text(self, s: str) -> None:
        (self.cell if self.cell is not None else self.out).append(s)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag == "table":
            self.in_table += 1
            self.rows = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
            self.span = int(dict(attrs).get("rowspan") or 1)
        elif tag == "li":
            self.text("\n- ")
        elif tag in ("strong", "b"):
            self.text("**")
        elif tag in self.BLOCK and self.cell is None:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip -= 1
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.fill_spans()
            if self.span > 1:
                self.spans[len(self.row)] = [squash("".join(self.cell)), self.span - 1]
            self.row.append(squash("".join(self.cell)).replace("|", "/"))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.fill_spans()
            if any(self.row):
                self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.in_table -= 1
            self.spans = {}
            self.out.append("\n" + md_table(self.rows) + "\n")
            self.rows = []
        elif tag in ("strong", "b"):
            self.text("**")
        elif tag in self.BLOCK and self.cell is None:
            self.out.append("\n")

    def fill_spans(self) -> None:
        """Put the text of a cell from a row above (rowspan) into this row's matching column."""
        while len(self.row) in self.spans and self.spans[len(self.row)][1] > 0 and self.row is not None:
            span = self.spans[len(self.row)]
            span[1] -= 1
            self.row.append(span[0])

    def handle_data(self, data):
        if not self.skip:
            self.text(data)


def squash(s: str) -> str:
    s = re.sub(r"\*\*\s*\*\*", "", s.replace("\xa0", " "))
    s = re.sub(r"\*\*(\s*)\*\*", r"\1", s)
    s = re.sub(r"\*\*\s*$|^\s*\*\*", "", s.strip()) if s.strip().count("**") % 2 else s
    return re.sub(r"\s+", " ", s).strip()


def md_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows[1:]])


def to_markdown(html: str) -> str:
    p = ToMarkdown()
    p.feed(html)
    lines = []
    for line in "".join(p.out).replace("\xa0", " ").splitlines():
        line = line.strip() if line.lstrip().startswith("|") else squash(re.sub(r"\*\*([\s.:]*)\*\*", r"\1", line))
        if line and line not in ("-->", "**", "-"):
            lines.append(line)
    return "\n".join(lines)


def between(text: str, start: str, end: str) -> str:
    i = text.find(start)
    if i < 0:
        raise ValueError(f"start marker {start!r} not found")
    j = text.find(end, i + len(start))
    return text[i:j if j > 0 else None]


def drop(text: str, first: str, until: str) -> str:
    i, j = text.find(first), text.find(until)
    return text[:i] + text[j:] if 0 <= i < j else text


SECTION = re.compile(r"^\*\*(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+([^*:]{3,90}?)(?:[\s:.]+\*\*|\*\*(?![A-Za-z]))[\s:]*(.*)$")


def short_heading(line: str) -> bool:
    """On pages without numbered sections, a short line that is not a sentence, a list item or a table row."""
    plain = line.replace("**", "").strip()
    return (len(plain) <= 60 and len(plain.split()) <= 8 and not plain[:1] in "|-*" and plain[-1:] not in ".;,"
            and not plain.replace(" ", "").isdigit() and plain not in ("Apply Online",))


def add_headings(text: str, short_lines: bool = False) -> str:
    """'**3.3 Workload Policy:** Course registration ...' -> '## 3.3 Workload Policy' + the paragraph."""
    out = []
    for line in text.splitlines():
        m = SECTION.match(line)
        if short_lines and short_heading(line):
            out += ["", "## " + line.replace("**", "").strip().rstrip(":"), ""]
        elif m:
            number, title, rest = m.groups()
            out += ["", f"## {number} {title.strip().rstrip(':.')}", ""] + ([rest] if rest.strip() else [])
        elif re.fullmatch(r"\*\*[^*]{4,80}\*\*", line) and not line.startswith("**Table"):
            out += ["", "## " + line.strip("*").strip().rstrip(":."), ""]
        else:
            out.append(line)
    text = "\n".join(out).replace("**", "")       # bold was only needed to find the headings
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


# ── fetching ─────────────────────────────────────────────────────────────────

def download(urls: list[str]) -> tuple[str, str]:
    errors = []
    for url in urls:
        try:
            r = httpx.get(url, timeout=60, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 UniMate"})
            if r.status_code == 200 and len(r.text) > 2000:
                return url, r.text
            errors.append(f"{url}: HTTP {r.status_code}")
        except httpx.HTTPError as err:
            errors.append(f"{url}: {err}")
    raise RuntimeError("; ".join(errors))


def header(doc_id: str, src: dict, url: str) -> str:
    archived = "web.archive.org" in url
    note = (f"Official page: {src['urls'][0]} (it returned an error when fetched, so this is the Internet Archive "
            f"copy of that page: {url})") if archived else f"Official page: {url}"
    return f"# {src['title']}\n\n<!-- doc: {doc_id} -->\nInternational Islamic University Chittagong (IIUC). {note}. Fetched {config.now():%Y-%m-%d}.\n\n"


def fetch(doc_id: str) -> str:
    src = SOURCES[doc_id]
    url, html = download(src["urls"])
    body = between(to_markdown(html), src["start"], src["end"])
    if "drop" in src:
        body = drop(body, *src["drop"])
    text = header(doc_id, src, url) + add_headings(body, src.get("short_headings", False))
    (config.SOURCES / "text").mkdir(parents=True, exist_ok=True)
    (config.SOURCES / "text" / f"{doc_id}.md").write_text(text, encoding="utf-8")
    if doc_id == "CURRICULUM":
        build_catalog(html, url)
    return url


# ── the course catalog (from the curriculum page) ────────────────────────────

def category(code: str, semester: int) -> str:
    prefix = code.split("-")[0]
    if code in NOT_COUNTED:
        return "not_counted"
    if code in ("CSE-4708", "CSE-4800", "CSE-4822"):
        return "fieldwork_project_viva"
    if prefix == "CSE":
        return "cse_elective" if semester == 8 and code not in REQUIRED_8TH else "cse_core"
    if prefix in ("MATH", "STAT"):
        return "math_stat"
    if prefix in ("PHY", "CHEM"):
        return "basic_science"
    if prefix in ("EEE", "ME"):
        return "other_engineering"
    if prefix in ("ACC", "ECON", "MGT"):
        return "interdisciplinary"
    return "university_requirement"     # UREL, UREM, URED, URIH, GEBL, GEHE


def kind(code: str, title: str) -> str:
    if code == "CSE-4800":
        return "project"
    if code == "CSE-4822":
        return "viva"
    if code == "CSE-4708":
        return "fieldwork"
    return "lab" if re.search(r"\bLab\b", title) else "theory"


def build_catalog(html: str, url: str) -> None:
    courses = []
    for number, block in re.findall(r"Semester Number:\s*(\d)(.*?)(?=Semester Number:|Copyright)", html, re.S):
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", block, re.S):
            cells = [squash(re.sub(r"<[^>]+>", " ", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            if len(cells) < 5 or not re.fullmatch(r"[A-Z]{2,5}-\d{4}", cells[1]):
                continue
            code, title, credits, prereq = cells[1], cells[2], float(cells[3]), cells[4]
            sem = int(number)
            courses.append({"code": code, "title": title, "credits": credits, "semester": sem,
                            "prerequisites": re.findall(r"[A-Z]{2,5}-\d{4}", prereq),
                            "category": category(code, sem), "kind": kind(code, title)})
    required = sum(c["credits"] for c in courses if c["category"] not in ("cse_elective", "not_counted"))
    listed = sum(c["credits"] for c in courses if c["category"] != "cse_elective")
    cse_required = sum(c["credits"] for c in courses if c["category"] == "cse_core")
    electives = CSE_COURSES_CH - cse_required        # the page's summary: CSE courses = 99 CH, electives included
    catalog = {
        "university": "International Islamic University Chittagong (IIUC)",
        "program": "B.Sc. in Computer Science and Engineering (CSE)",
        "source": url,
        "fetched": f"{config.now():%Y-%m-%d}",
        "total_credits": 163,
        "elective_credits_required": electives,
        "notes": [
            "Courses, credits and prerequisites are copied from the curriculum page. An empty prerequisite cell is "
            "stored as no prerequisite.",
            "The page lists all 8th-semester courses together. CSE-4805, CSE-4822 and MGT-3601 are treated as "
            "required and the other 8th-semester courses as electives.",
            f"elective_credits_required = {CSE_COURSES_CH:g} CH of CSE courses (the page's Summary of Courses) - "
            f"{cse_required:g} CH of required CSE courses listed = {electives:g} CH, i.e. three theory + lab "
            "elective pairs. The page does not state the elective rule; confirm it with the department.",
            f"The page says 163 CH. The listed rows add up to {listed + electives:g} CH: the university "
            f"requirement rows give 16 CH where the Summary of Courses says 13, and semester 3 lists 11 courses / "
            f"24 CH where the semester summary says 10 / 21. So URED-2305 Comparative Religion (3 CH) is kept in "
            f"the catalog but not counted: {required:g} required CH + {electives:g} elective CH = "
            f"{required + electives:g} CH. The page does not say why; confirm with the department.",
            "CSE-4827 lists MATH-3501 as its prerequisite, but no MATH-3501 appears in the curriculum.",
        ],
        "courses": courses,
    }
    path = config.CATALOG
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"catalog: {len(courses)} courses, {required:g} required CH, {electives:g} elective CH "
          f"-> {path.relative_to(config.ROOT)}")


if __name__ == "__main__":
    for doc_id in sys.argv[1:] or list(SOURCES):
        print(f"{doc_id:16} {fetch(doc_id)}", flush=True)
