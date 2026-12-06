"""The search eval's file tree (SPEC-P4.6): realistic targets + deterministic look-alike distractors.

Everything is generated (no real user files), so the eval runs anywhere and gives the same numbers each time.
Distractors share words with the targets (other months, other vendors, other drafts), so ranking matters, not just
matching.
"""
from __future__ import annotations

import os
import random
from pathlib import Path

SEED = 46
BASE_MTIME = 1_735_689_600  # 2025-01-01 UTC; every file gets a fixed mtime so recency tie-breaks are reproducible

# Files the filename cases look for (contents irrelevant: the filename index never reads them).
NAMED_FILES = [
    "Documents/Finance/Invoices/2024/invoice-2024-03-acme.pdf",
    "Documents/Finance/Taxes/ITR-2023-24-acknowledgement.pdf",
    "Documents/Finance/Bank/hdfc-statement-2024-11.pdf",
    "Documents/Finance/budget-2025.xlsx",
    "Documents/Personal/passport-scan.jpg",
    "Documents/Personal/aadhaar-card.pdf",
    "Documents/Personal/Resume/Resume_2025_final.docx",
    "Documents/Personal/rent-agreement-flat-302.pdf",
    "Documents/Work/Reports/Q3-sales-report.pptx",
    "Documents/Work/Reports/quarterly-review-q2.docx",
    "Documents/Work/onboarding-checklist.docx",
    "Documents/Work/Contracts/NDA-orbit-labs-signed.pdf",
    "Pictures/Trips/Goa-2024/IMG_20240312_beach.jpg",
    "Pictures/Screenshots/Screenshot 2025-02-14 093011.png",
    "Pictures/wedding-album-cover.psd",
    "Music/lofi-study-mix.mp3",
    "Videos/Family/diwali-2023.mp4",
    "Downloads/node-v22.11.0-x64.msi",
    "Downloads/python-3.11.9-amd64.exe",
    "Downloads/Zoom_meeting_recording_2025-01-20.mp4",
    "Projects/agentos-core/backend/app/main.py",
    "Projects/agentos-core/docs/ARCHITECTURE.md",
    "Projects/agentos-core/apps/desktop/src-tauri/tauri.conf.json",
    "Projects/portfolio-site/src/components/HeroBanner.tsx",
    "Projects/portfolio-site/package.json",
    "Projects/ml-notebooks/churn-prediction.ipynb",
    "Projects/ml-notebooks/data/customers_2024.csv",
    "College/Semester-6/DBMS/normalization-notes.pdf",
    "College/Semester-6/OS/process-scheduling-assignment.docx",
    "College/Certificates/aws-cloud-practitioner.pdf",
]

# Files the content cases look for: what the user remembers is inside, not the name.
CONTENT_FILES = {
    "Notes/offsite-planning.md": "Team offsite in Goa for the second week of March. Budget is four lakh rupees for "
        "twenty people. Hotel shortlist: a beach resort near Calangute with a conference hall. Travel by train.",
    "Notes/meeting-2024-05-12.md": "Weekly sync. Decision: migrate the reporting database from MySQL to Postgres "
        "before the June release. Ravi owns the migration plan; rollback script needed.",
    "Notes/recipes/paneer-butter-masala.txt": "Paneer butter masala. Soak cashews, blend with tomatoes, simmer with "
        "butter and cream, add kasuri methi and the paneer cubes at the end.",
    "Notes/research/llm-caching.md": "Prompt caching: reuse the stable system prompt prefix so the provider bills "
        "cached input tokens at a tenth of the price. Measure hit rate per conversation.",
    "Documents/Letters/landlord-deposit.txt": "Dear Mr. Sharma, I vacated flat 302 on 31 January and request the "
        "refund of my security deposit of 60,000 rupees within fifteen days as per the agreement.",
    "Documents/Travel/visa-checklist.md": "Schengen visa documents: passport valid six months, two photographs, "
        "bank statements for three months, travel insurance, hotel bookings, leave letter from employer.",
    "Projects/scripts/backup.py": "# nightly backup of the photos folder to the NAS with rsync\nimport subprocess\n"
        "subprocess.run(['rsync', '-a', '--delete', 'Pictures/', 'nas:/backup/pictures/'])\n",
    "Documents/Health/vaccination-record.txt": "Vaccination record. Tetanus booster given March 2016, next dose due "
        "2026. Hepatitis B series complete. Flu shot every October.",
    "Documents/Car/insurance-renewal.txt": "Motor insurance renewal reminder: comprehensive policy for the Baleno, "
        "premium 14,200 rupees, no-claim bonus 35 percent, renew before 18 April.",
    "Documents/Work/interview-feedback.md": "Candidate feedback for the backend engineer role: strong on system "
        "design and SQL, weaker on concurrency. Recommend a second round focused on async Python.",
    "Notes/books-to-read.md": "Reading list: Designing Data-Intensive Applications, The Pragmatic Programmer, "
        "Thinking Fast and Slow, Sapiens, and Atomic Habits.",
    "Notes/wifi-router-setup.txt": "Router setup: firmware updated, guest network on 5 GHz band, parental controls "
        "for the kids tablet, port forwarding for the home server on 8443.",
    "Documents/Finance/loan-emi-schedule.csv": "month,emi,principal,interest\n2025-01,21450,9800,11650\n"
        "2025-02,21450,9890,11560\nhome loan EMI schedule from the bank\n",
    "College/Semester-6/DBMS/viva-questions.md": "Viva questions: explain third normal form and BCNF, what is a "
        "lossless join decomposition, difference between clustered and non-clustered indexes.",
    "Notes/gift-ideas.md": "Gift ideas for Amma's birthday: silk saree, a tabletop herb garden, noise cancelling "
        "headphones, or a weekend trip to Ooty.",
}

# Word stock for distractors: shares words with the targets on purpose.
_VENDORS = ["acme", "globex", "initech", "umbrella", "hooli", "stark", "wayne", "zenith"]
_TOPICS = ["report", "review", "notes", "draft", "summary", "plan", "budget", "checklist", "invoice", "statement"]
_FOLDERS = ["Documents/Archive", "Documents/Work/Old", "Downloads", "Desktop", "Documents/Finance/Old",
            "Projects/misc", "College/Semester-5", "Pictures/Misc"]
_EXTS = ["pdf", "docx", "xlsx", "txt", "png", "jpg", "pptx", "csv", "zip", "md"]
_FILLER = ("the quarterly numbers look fine and the team will revisit the schedule next week after the vendor call "
           "please share the updated document with everyone before friday so we can close the item on time").split()


def distractor_paths(rng: random.Random, count: int = 600) -> list[str]:
    """Look-alikes; never a target's exact stem (a case must have one right answer)."""
    taken = {Path(p).stem.lower() for p in [*NAMED_FILES, *CONTENT_FILES]}
    paths: set[str] = set()
    while len(paths) < count:
        folder = rng.choice(_FOLDERS)
        kind = rng.randrange(4)
        if kind == 0:
            name = f"invoice-{rng.choice(['2023', '2024', '2025'])}-{rng.randrange(1, 13):02d}-{rng.choice(_VENDORS)}"
        elif kind == 1:
            name = f"{rng.choice(_TOPICS)}-{rng.choice(_TOPICS)}-v{rng.randrange(1, 9)}"
        elif kind == 2:
            name = f"{rng.choice(['Q1', 'Q2', 'Q3', 'Q4'])}-{rng.choice(_TOPICS)}-{rng.choice(_VENDORS)}"
        else:
            name = f"IMG_2024{rng.randrange(1, 13):02d}{rng.randrange(1, 29):02d}_{rng.randrange(100000, 999999)}"
        if name.lower() not in taken:
            paths.add(f"{folder}/{name}.{rng.choice(_EXTS)}")
    return sorted(paths)


def distractor_text(rng: random.Random) -> str:
    return " ".join(rng.choice(_FILLER) for _ in range(rng.randrange(40, 120))) + "."


def build(root: Path) -> dict[str, int]:
    """Writes the tree under `root` (which must be empty or missing); returns counts."""
    rng = random.Random(SEED)
    root.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {p: "" for p in NAMED_FILES}
    files.update(CONTENT_FILES)
    for path in distractor_paths(rng):
        files.setdefault(path, "")
    for i in range(60):  # text documents for content search to rank against
        files[f"Notes/archive/note-{i:03d}.md"] = distractor_text(rng)
    for i, (rel, text) in enumerate(sorted(files.items())):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text or f"placeholder {i}\n", encoding="utf-8")
        mtime = BASE_MTIME + rng.randrange(0, 365 * 86400)
        os.utime(target, (mtime, mtime))
    return {"files": len(files), "content_files": len(CONTENT_FILES) + 60}
