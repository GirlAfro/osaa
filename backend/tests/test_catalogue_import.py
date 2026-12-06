import json

from sqlalchemy import select

from app.models import Criterion
from app.services.catalogue_import import import_catalogue
from conftest import login_headers


def catalogue_path() -> str:
    return "data/pci_dss_v4_0_1_catalogue.json"


def test_catalogue_import_is_complete_and_idempotent(client, db_session, lead_assessor) -> None:
    # FR-01: importing the catalogue preserves legacy criterion text and is repeatable.
    payload = json.loads(open(catalogue_path(), encoding="utf-8").read())
    for item in payload["criteria"][:13]:
        db_session.add(Criterion(requirement_id=item["requirement_id"], title="Legacy title", requirement_text="Legacy text", assessment_question="Legacy question"))
    db_session.commit()
    first = import_catalogue(db_session, catalogue_path())
    assert first == {"created": 247, "updated": 13, "unchanged": 0}
    assert db_session.scalar(select(Criterion).where(Criterion.requirement_id == "1.1.1")).requirement_text == "Legacy text"
    second = import_catalogue(db_session, catalogue_path())
    assert second == {"created": 0, "updated": 0, "unchanged": 260}
    assert db_session.query(Criterion).count() == 260

    response = client.get("/api/criteria", headers=login_headers(client, lead_assessor.email))
    assert response.status_code == 200
    criterion = next(item for item in response.json() if item["requirement_id"] == "12.10.6")
    assert len(criterion["testing_procedures"]) == 2
