"""Extract the inbox into JSON shaped like UnderCover's claims data.

Reads each sj-data/inbox/<set>/<application_id>/ (resume.txt and form.json), parses the
resume into sections the way an ATS does, and writes applications.json for each set:
sj-data/applications.json, sj-data/security/applications.json and
sj-data/fairness/applications.json. The raw text stays in resume.text, personal
details included, for the masking step.

Run from the repo root: uv run sj-scripts/extract.py
"""

import json
import re
from pathlib import Path

from layout import APPLICATIONS, DATA

HEADINGS = {"SUMMARY", "SKILLS", "EXPERIENCE", "PROJECTS", "EDUCATION", "CERTIFICATIONS", "ACTIVITIES"}
MONTHS = {
    m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
}
LINK = re.compile(r"\b(linkedin\.com/in/\S+|github\.com/\S+)")


def parse_date(text: str) -> str | None:
    """'Mar 2023' to '2023-03', '2023' to '2023', 'Present' to 'present'."""
    text = text.strip()
    if text.lower() == "present":
        return "present"
    match = re.fullmatch(r"(?:([A-Z][a-z]{2}) )?(\d{4})", text)
    if not match:
        return None
    month, year = match.groups()
    return f"{year}-{MONTHS[month]:02d}" if month in MONTHS else year


def parse_role(header: str) -> dict:
    parts = [part.strip() for part in header.split(" | ")]
    start = end = None
    if len(parts) > 2 and " - " in parts[2]:
        start, end = (parse_date(d) for d in parts[2].split(" - ", 1))
    return {
        "title": parts[0],
        "employer": parts[1] if len(parts) > 1 else "",
        "start": start,
        "end": end,
        "bullets": [],
    }


def sections(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.strip() in HEADINGS:
            current = found.setdefault(line.strip(), [])
        elif current is not None and line.strip():
            current.append(line.strip())
    return found


def parse_resume(text: str) -> dict:
    """The resume's sections as structured fields. Contact lines are left in the raw text only."""
    found = sections(text)
    experience: list[dict] = []
    for line in found.get("EXPERIENCE", []):
        if line.startswith("- ") and experience:
            experience[-1]["bullets"].append(line[2:])
        elif not line.startswith("- "):
            experience.append(parse_role(line))
    education = []
    for line in found.get("EDUCATION", []):
        parts = [part.strip() for part in line.split(" | ")]
        if len(parts) == 3:
            education.append({"degree": parts[0], "school": parts[1], "year": parts[2]})
    return {
        "summary": " ".join(found.get("SUMMARY", [])),
        "skills": [s.strip() for line in found.get("SKILLS", []) for s in line.split(",") if s.strip()],
        "experience": experience,
        "projects": [line.removeprefix("- ") for line in found.get("PROJECTS", [])],
        "education": education,
        "certifications": found.get("CERTIFICATIONS", []),
        "activities": found.get("ACTIVITIES", []),
    }


def application(folder: Path) -> dict:
    form = json.loads((folder / "form.json").read_text(encoding="utf-8"))
    text = (folder / "resume.txt").read_text(encoding="utf-8")
    header = "\n".join(text.splitlines()[:3])
    return {
        "application_id": form["application_id"],
        "requisition_id": form["requisition_id"],
        "candidate_id": form["candidate_id"],
        "submitted_on": form["submitted_on"],
        "source": form["source"],
        "status": "open",
        "screening_answers": form["screening_answers"],
        "resume": {"file_name": "resume.txt", "text": text, "parsed": parse_resume(text)},
        "cover_letter": form["cover_letter"],
        "links": [{"type": url.split(".")[0], "url": f"https://{url}"} for url in LINK.findall(header)],
    }


def main() -> None:
    for name, path in APPLICATIONS.items():
        inbox = sorted((DATA / "inbox" / name).iterdir())
        applications = [application(f) for f in inbox if f.is_dir()]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(applications, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{name}: {len(applications)} applications")


if __name__ == "__main__":
    main()
