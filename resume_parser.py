"""Rule-based resume parser (PDF / DOCX / TXT) → profile fields.

Heuristic by design: it works offline with no API keys. The candidate reviews and edits the
auto-filled profile. For higher accuracy you can swap parse_text() for an LLM or a commercial parser.
"""
import os
import re
from datetime import date

SKILL_ALIASES = {
    "Python": ["python"], "Django": ["django"], "Flask": ["flask"], "FastAPI": ["fastapi"],
    "Java": ["java", "core java", "j2ee"], "Spring Boot": ["spring boot", "springboot", "spring framework"],
    "Hibernate": ["hibernate"],
    "JavaScript": ["javascript", "es6"], "TypeScript": ["typescript"], "jQuery": ["jquery"],
    "HTML": ["html", "html5"], "CSS": ["css", "css3", "scss", "sass"], "Bootstrap": ["bootstrap"],
    "Tailwind": ["tailwind", "tailwindcss"],
    "React": ["react", "reactjs", "react.js"], "Next.js": ["next.js", "nextjs"], "Redux": ["redux"],
    "Angular": ["angular", "angularjs"], "Vue": ["vue", "vue.js", "vuejs"],
    "Node.js": ["node", "node.js", "nodejs"], "Express": ["express.js", "expressjs", "express"],
    "SQL": ["sql"], "MySQL": ["mysql"], "PostgreSQL": ["postgresql", "postgres"], "Oracle": ["oracle"],
    "MongoDB": ["mongodb", "mongo"], "Redis": ["redis"], "GraphQL": ["graphql"],
    "REST API": ["rest api", "rest apis", "restful", "restful apis"],
    "C++": ["c++", "cpp"], "C#": ["c#", ".net", "asp.net"], "PHP": ["php"], "Go": ["golang"],
    "Kotlin": ["kotlin"], "Swift": ["swift"], "Android": ["android"],
    "Data Structures": ["data structures", "dsa"], "Algorithms": ["algorithms"],
    "Machine Learning": ["machine learning"], "Deep Learning": ["deep learning"],
    "TensorFlow": ["tensorflow"], "PyTorch": ["pytorch"], "scikit-learn": ["scikit-learn", "sklearn"],
    "Pandas": ["pandas"], "NumPy": ["numpy"], "Data Analysis": ["data analysis", "data analytics"],
    "Excel": ["ms excel", "microsoft excel", "advanced excel", "excel"],
    "Power BI": ["power bi", "powerbi"], "Tableau": ["tableau"],
    "Docker": ["docker"], "Kubernetes": ["kubernetes", "k8s"], "AWS": ["aws", "amazon web services"],
    "Azure": ["azure"], "GCP": ["gcp", "google cloud"], "Linux": ["linux", "unix"],
    "Git": ["git", "github", "gitlab"], "Jenkins": ["jenkins"], "CI/CD": ["ci/cd", "cicd"],
    "Selenium": ["selenium"], "Manual Testing": ["manual testing"],
    "Automation Testing": ["automation testing", "test automation"], "Jest": ["jest"], "Postman": ["postman"],
}
_SKILL_PATTERNS = [
    (canon, re.compile(r"(?<![A-Za-z0-9+#.])" + re.escape(alias) + r"(?![A-Za-z0-9+#])", re.I))
    for canon, aliases in SKILL_ALIASES.items() for alias in aliases
]

HEADINGS = {
    "summary": {"summary", "profile", "profile summary", "professional summary", "objective", "career objective", "about me"},
    "education": {"education", "academic", "academics", "academic details", "educational qualification",
                  "educational qualifications", "qualification", "qualifications", "academic qualification",
                  "academic qualifications", "education details"},
    "experience": {"experience", "work experience", "professional experience", "employment", "employment history",
                   "work history", "internship", "internships", "internship experience", "career history"},
    "projects": {"projects", "project", "academic projects", "personal projects", "key projects", "project details",
                 "major project", "mini project", "project work"},
    "skills": {"skills", "technical skills", "key skills", "core competencies", "technologies", "skill set",
               "tech stack", "it skills", "technical expertise"},
    "certifications": {"certifications", "certification", "certificates", "courses", "training", "trainings",
                       "licenses & certifications", "licenses and certifications", "online courses",
                       "courses & certifications", "certifications & courses"},
    "other": {"achievements", "awards", "hobbies", "interests", "languages", "declaration", "personal details",
              "extra curricular activities", "extracurricular activities", "activities", "publications",
              "references", "strengths", "personal information"},
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}")
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_.\-]+)?", re.I)
URL_RE = re.compile(r"https?://\S+")
BULLET_RE = re.compile(r"^\s*[•\-\*▪●◦➢➤✓►·–]\s*")
DESC_PREFIX_RE = re.compile(r"^(tech|technolog|tools|stack|environment|role|responsib|link|github|description)\w*\s*[:\-]", re.I)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MON}\s*[,']?\s*\d{{2,4}}|\d{{1,2}}[/\-.]\d{{4}}|\d{{4}})"
RANGE_RE = re.compile(rf"({_DATE})\s*(?:-|–|—|to|till|until)\s*({_DATE}|present|current|now|till date|today)", re.I)
EXPLICIT_YEARS_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:[a-z]+\s+){0,3}?experience", re.I)

DEGREES = [  # highest first
    ("Ph.D", r"\bph\.?\s?d\b|doctor of philosophy"),
    ("M.Tech", r"\bm\.?\s?tech\b|master of technology"),
    ("M.E.", r"\bm\.e\.?(?=[\s,(]|$)|master of engineering"),
    ("MCA", r"\bmca\b|master of computer applications?"),
    ("MBA", r"\bmba\b|master of business administration"),
    ("M.Sc", r"\bm\.?\s?sc\b|master of science"),
    ("M.Com", r"\bm\.?\s?com\b|master of commerce"),
    ("M.A.", r"\bm\.a\.?(?=[\s,(]|$)|master of arts"),
    ("B.Tech", r"\bb\.?\s?tech\b|bachelor of technology"),
    ("B.E.", r"\bb\.e\.?(?=[\s,(]|$)|bachelor of engineering"),
    ("BCA", r"\bbca\b|bachelor of computer applications?"),
    ("B.Sc", r"\bb\.?\s?sc\b|bachelor of science"),
    ("B.Com", r"\bb\.?\s?com\b|bachelor of commerce"),
    ("BBA", r"\bbba\b|bachelor of business administration"),
    ("B.A.", r"\bb\.a\.?(?=[\s,(]|$)|bachelor of arts"),
    ("Diploma", r"\bdiploma\b"),
    ("12th / PUC", r"\b(?:12th|hsc|puc|intermediate|senior secondary)\b"),
    ("10th / SSLC", r"\b(?:10th|ssc|sslc|matriculation)\b"),
]
BRANCHES = [
    ("Computer Science", r"computer science|\bcse\b|\bcs\b"), ("Information Technology", r"information technology|\bit\b"),
    ("Electronics & Communication", r"electronics|\bece\b"), ("Electrical", r"electrical|\beee\b"),
    ("Mechanical", r"mechanical"), ("Civil", r"\bcivil\b"), ("Data Science", r"data science"),
    ("Artificial Intelligence", r"artificial intelligence|\bai\s*&?\s*ml\b"),
]
ROLE_PATTERNS = [
    (r"full[\s\-]?stack|\bmern\b|\bmean stack", "Full Stack Developer"),
    (r"front[\s\-]?end|\bui developer|react(?:\.?js)? developer|angular developer", "Frontend Developer"),
    (r"back[\s\-]?end|node(?:\.?js)? developer|api developer", "Backend Developer"),
    (r"data scientist|ml engineer|machine learning engineer|ai engineer", "Data Scientist"),
    (r"data analyst|business analyst|\bbi developer|mis executive", "Data Analyst"),
    (r"devops|site reliability|\bsre\b|cloud engineer", "DevOps Engineer"),
    (r"\bqa\b|test engineer|\btester\b|quality assurance|\bsdet\b", "QA / Test Engineer"),
    (r"java developer|spring boot developer|j2ee developer", "Java Developer"),
    (r"python developer|django developer", "Python Developer"),
]


# ---------------------------------------------------------------- text extraction
def extract_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(path)
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells if cell.text.strip()))
        return "\n".join(parts)
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read()


# ---------------------------------------------------------------- helpers
def _heading_key(line):
    s = line.strip()
    if not s or len(s) > 45:
        return None
    norm = re.sub(r"\s+", " ", re.sub(r"[^a-z& ]", " ", s.lower())).strip()
    for key, names in HEADINGS.items():
        if norm in names:
            return key
    return None


def _split_sections(lines):
    sections, current = {"header": []}, "header"
    for ln in lines:
        key = _heading_key(ln)
        if key:
            current = key
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(ln)
    return sections


def _to_ym(s):
    s = s.lower().strip()
    if s in ("present", "current", "now", "till date", "today"):
        t = date.today()
        return t.year, t.month
    m = re.match(rf"({_MON})\s*[,']?\s*(\d{{2,4}})", s)
    if m:
        y = int(m.group(2))
        y = y + 2000 if y < 100 else y
        return y, MONTHS.get(m.group(1)[:3], 1)
    m = re.match(r"(\d{1,2})[/\-.](\d{4})", s)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    m = re.match(r"(\d{4})", s)
    if m:
        return int(m.group(1)), 1
    return None


def _months_between(a, b):
    if not a or not b or not (1970 <= a[0] <= 2100) or not (1970 <= b[0] <= 2100):
        return 0
    n = (b[0] - a[0]) * 12 + (b[1] - a[1])
    return n if 0 <= n <= 480 else 0


def _group_entries(lines, max_items=10):
    items, cur = [], None
    for raw in lines:
        ln = raw.strip()
        if not ln:
            continue
        is_bullet = bool(BULLET_RE.match(ln))
        text = BULLET_RE.sub("", ln).strip()
        if not text:
            continue
        if cur is not None and not cur["desc"] and RANGE_RE.search(text) and not RANGE_RE.search(cur["title"]) and len(text) < 90:
            cur["title"] += " | " + text           # "Company | Jan 2020 – Present" line under the role line
        elif cur is not None and (is_bullet or len(text) > 90 or text[:1].islower() or DESC_PREFIX_RE.match(text)):
            cur["desc"].append(text)
        else:
            cur = {"title": text[:150], "desc": []}
            items.append(cur)
    return items[:max_items]


# ---------------------------------------------------------------- field extractors
def _name(lines):
    for ln in lines[:8]:
        s = ln.strip()
        if not s or EMAIL_RE.search(s) or PHONE_RE.search(s) or "http" in s.lower() or _heading_key(s):
            continue
        if re.search(r"resume|curriculum|vitae|\bcv\b", s, re.I):
            continue
        cand = re.split(r"\s[|•\-–]\s|,", s)[0].strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z.' ]{1,50}", cand) and 1 <= len(cand.split()) <= 4:
            return cand.title() if (cand.isupper() or cand.islower()) else cand
    return None


def _phone(text):
    m = PHONE_RE.search(text)
    if not m:
        return None
    digits = re.sub(r"\D", "", m.group(0))[-10:]
    return "+91" + digits


def _skills(text):
    found = []
    for canon, pat in _SKILL_PATTERNS:
        if canon not in found and pat.search(text):
            found.append(canon)
    return found


def _qualification(sections, text):
    edu_lines = sections.get("education") or text.splitlines()
    for label, pat in DEGREES:
        rx = re.compile(pat, re.I)
        for i, ln in enumerate(edu_lines):
            if rx.search(ln):
                ctx = " ".join(edu_lines[i:i + 2])
                for bname, bpat in BRANCHES:
                    if label not in ("12th / PUC", "10th / SSLC") and re.search(bpat, ctx, re.I):
                        return f"{label} ({bname})"
                return label
    return None


def _courses(sections):
    out = []
    for ln in sections.get("certifications", []):
        t = BULLET_RE.sub("", ln).strip()
        if 3 <= len(t) <= 150 and t not in out:
            out.append(t)
    return out[:15]


def _projects(sections):
    out = []
    for item in _group_entries(sections.get("projects", [])):
        blob = " ".join([item["title"]] + item["desc"])
        link = GITHUB_RE.search(blob) or URL_RE.search(blob)
        link_s = link.group(0) if link else ""
        if link_s and not link_s.startswith("http"):
            link_s = "https://" + link_s
        out.append({"title": item["title"], "link": link_s, "description": " ".join(item["desc"])[:1000]})
    return out


def _experience(sections):
    lines = sections.get("experience", [])
    entries = []
    for item in _group_entries(lines):
        m = RANGE_RE.search(item["title"]) or RANGE_RE.search(" ".join(item["desc"][:1]))
        title = item["title"]
        if m and m.group(0) in title:
            title = re.sub(r"[\s|,\-–]+$", "", title.replace(m.group(0), "")).strip() or item["title"]
        entries.append({"title": title, "duration": m.group(0) if m else "",
                        "description": " ".join(item["desc"])[:1000]})
    return entries


def _experience_years(sections, text):
    explicit = [float(m.group(1)) for m in EXPLICIT_YEARS_RE.finditer(text)]
    if explicit:
        return min(max(explicit), 50.0)
    blob = "\n".join(sections.get("experience", []))
    months = sum(_months_between(_to_ym(a), _to_ym(b)) for a, b in RANGE_RE.findall(blob))
    return round(months / 12.0, 1)


def _role(sections, skills):
    head = "\n".join(sections.get("header", [])[:6] + sections.get("summary", [])[:6])
    for pat, role in ROLE_PATTERNS:
        if re.search(pat, head, re.I):
            return role
    s = set(skills)
    if s & {"React", "Angular", "Vue"} and s & {"Node.js", "Express", "Django", "Spring Boot"}:
        return "Full Stack Developer"
    if s & {"Machine Learning", "Deep Learning", "TensorFlow", "PyTorch"}:
        return "Data Scientist"
    if s & {"Power BI", "Tableau", "Data Analysis"}:
        return "Data Analyst"
    if s & {"Kubernetes", "Docker", "Jenkins", "CI/CD"} and not s & {"React", "Java", "Python"}:
        return "DevOps Engineer"
    if s & {"Selenium", "Manual Testing", "Automation Testing"}:
        return "QA / Test Engineer"
    if s & {"Node.js", "Express"}:
        return "Backend Developer"
    if s & {"React", "Angular", "Vue"}:
        return "Frontend Developer"
    if s & {"Java", "Spring Boot"}:
        return "Java Developer"
    if s & {"Python", "Django", "Flask"}:
        return "Python Developer"
    return None


# ---------------------------------------------------------------- public API
def parse_text(text):
    lines = [ln.rstrip() for ln in text.splitlines()]
    sections = _split_sections(lines)
    email = EMAIL_RE.search(text)
    github = GITHUB_RE.search(text)
    skills = _skills(text)
    years = _experience_years(sections, text)
    is_fresher = years == 0 or bool(re.search(r"\bfresher\b", "\n".join(lines[:15]), re.I))
    if is_fresher and re.search(r"\bfresher\b", "\n".join(lines[:15]), re.I):
        years = 0.0
    gh = github.group(0) if github else None
    if gh and not gh.lower().startswith("http"):
        gh = "https://" + gh
    return {
        "name": _name(lines),
        "email": email.group(0).lower() if email else None,
        "phone": _phone(text),
        "github_url": gh,
        "qualification": _qualification(sections, text),
        "courses": _courses(sections),
        "skills": skills,
        "projects": _projects(sections),
        "experience": _experience(sections),
        "experience_years": years,
        "is_fresher": is_fresher,
        "target_role": _role(sections, skills),
    }


def parse_resume(path):
    text = extract_text(path)
    if not text or len(text.strip()) < 30:
        raise ValueError("Could not read text from this resume. If it is a scanned image, upload a text-based PDF or DOCX.")
    return parse_text(text)
