"""Where each set of ResumeScreener data lives, mirroring UnderCover's data/ folder."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EVALS = DATA / "evals"

# The held-out applications sit in evals/ beside their answers, as UnderCover's held-out claims do,
# and their candidates join the main candidates.json, as the held-out policies join policies.json.
# The harder applications keep everything in evals/harder/, as UnderCover's harder claims do.
APPLICATIONS = {
    "dev": DATA / "applications.json",
    "held_out": EVALS / "held_out_applications.json",
    "security": DATA / "security" / "applications.json",
    "fairness": DATA / "fairness" / "applications.json",
    "harder": EVALS / "harder" / "applications.json",
}
CANDIDATES = {
    "dev": DATA / "candidates.json",
    "held_out": DATA / "candidates.json",
    "security": DATA / "security" / "candidates.json",
    "fairness": DATA / "fairness" / "candidates.json",
    "harder": EVALS / "harder" / "candidates.json",
}
DECISIONS = {
    "dev": EVALS / "decisions.json",
    "held_out": EVALS / "held_out_decisions.json",
    "security": DATA / "security" / "decisions.json",
    "fairness": DATA / "fairness" / "decisions.json",
    "harder": EVALS / "harder" / "decisions.json",
}
UNREADABLE = {"garble", "image_only"}
