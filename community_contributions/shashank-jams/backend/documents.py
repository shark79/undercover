"""Company XYZ's documents, split into their numbered sections."""

import re
from functools import cache

from backend.db import DATA
from backend.schemas import Section

DOCUMENTS = {
    "rubric": ("screening_rubric.md", "rubric"),
    "job-description": ("job_description.md", "job description"),
}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)


def split(prefix: str, name: str, document: str) -> list[Section]:
    """Split a document at its numbered level-2 headings."""
    text = (DATA / name).read_text(encoding="utf-8")
    headings = list(HEADING.finditer(text))
    ends = [h.start() for h in headings[1:]] + [len(text)]
    return [
        Section(
            section_id=f"{prefix}-{h[1]}",
            title=h[2].strip(),
            document=document,
            text=text[h.start() : end].strip(),
        )
        for h, end in zip(headings, ends, strict=True)
    ]


@cache
def all_sections() -> list[Section]:
    """Return every section, the rubric's first."""
    return [
        section
        for prefix, (name, document) in DOCUMENTS.items()
        for section in split(prefix, name, document)
    ]
