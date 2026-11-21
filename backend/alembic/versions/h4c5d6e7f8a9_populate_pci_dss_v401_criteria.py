"""populate the PCI DSS v4.0.1 criteria catalogue"""

import json
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "h4c5d6e7f8a9"
down_revision: Union[str, None] = "g3b4c5d6e7f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _catalogue() -> list[dict[str, object]]:
    path = Path(__file__).resolve().parents[2] / "data" / "pci_dss_v401_criteria.json"
    with path.open(encoding="utf-8") as catalogue_file:
        return json.load(catalogue_file)["criteria"]


def _criterion_values(entry: dict[str, object]) -> dict[str, object]:
    return {
        key: entry[key]
        for key in (
            "standard_version",
            "requirement_id",
            "title",
            "requirement_text",
            "assessment_question",
        )
    }


def upgrade() -> None:
    op.add_column("criteria", sa.Column("requirement_text", sa.Text(), nullable=True))
    criteria = sa.table(
        "criteria",
        sa.column("id", sa.Integer()),
        sa.column("standard_version", sa.String(length=20)),
        sa.column("requirement_id", sa.String(length=100)),
        sa.column("title", sa.String(length=255)),
        sa.column("requirement_text", sa.Text()),
        sa.column("assessment_question", sa.Text()),
    )
    connection = op.get_bind()
    catalogue = _catalogue()

    for index, entry in enumerate(catalogue[:3], start=1):
        result = connection.execute(
            criteria.update()
            .where(criteria.c.id == index)
            .values(**_criterion_values(entry))
        )
        if result.rowcount == 0:
            connection.execute(criteria.insert().values(**_criterion_values(entry)))

    for entry in catalogue[3:]:
        exists = connection.execute(
            sa.select(criteria.c.id).where(
                criteria.c.requirement_id == entry["requirement_id"],
                criteria.c.standard_version == entry["standard_version"],
            )
        ).first()
        if exists is None:
            connection.execute(criteria.insert().values(**_criterion_values(entry)))


def downgrade() -> None:
    criteria = sa.table(
        "criteria",
        sa.column("id", sa.Integer()),
        sa.column("standard_version", sa.String(length=20)),
        sa.column("requirement_id", sa.String(length=100)),
        sa.column("title", sa.String(length=255)),
        sa.column("requirement_text", sa.Text()),
        sa.column("assessment_question", sa.Text()),
    )
    connection = op.get_bind()
    catalogue = _catalogue()

    for entry in catalogue[3:]:
        connection.execute(
            criteria.delete().where(
                criteria.c.requirement_id == entry["requirement_id"],
                criteria.c.standard_version == entry["standard_version"],
            )
        )

    for index in range(1, 4):
        connection.execute(
            criteria.update()
            .where(criteria.c.id == index)
            .values(
                standard_version="4.0.1",
                requirement_id=f"TBD-{index:02d}",
                title=f"Placeholder criterion {index}",
                requirement_text=None,
                assessment_question="",
            )
        )

    op.drop_column("criteria", "requirement_text")
