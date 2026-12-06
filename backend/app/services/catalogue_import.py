import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Criterion

DEFAULT_PATH = Path(__file__).resolve().parents[1] / ".." / "data" / "pci_dss_v4_0_1_catalogue.json"


def import_catalogue(db: Session, path: str | Path = DEFAULT_PATH) -> dict[str, int]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    summary = {"created": 0, "updated": 0, "unchanged": 0}
    for item in payload["criteria"]:
        existing = db.scalar(select(Criterion).where(Criterion.requirement_id == item["requirement_id"]))
        metadata = {key: item[key] for key in ("testing_procedures", "principal", "principal_title", "section", "section_title")}
        if existing is None:
            db.add(Criterion(
                standard_version="4.0.1",
                requirement_id=item["requirement_id"],
                title=item["title"],
                requirement_text=item["requirement_text"],
                assessment_question=f"Based on the evidence, is requirement {item['requirement_id']} in place? Refer to the testing procedures.",
                **metadata,
            ))
            summary["created"] += 1
            continue
        changed = any(getattr(existing, key) != value for key, value in metadata.items())
        for key, value in metadata.items():
            setattr(existing, key, value)
        summary["updated" if changed else "unchanged"] += 1
    db.commit()
    return summary
