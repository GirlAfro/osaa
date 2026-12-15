import os

from app.database import SessionLocal
from app.scripts.create_deployment_admin import (
    validate_deployment_target,
    verify_database_identity,
)
from app.services.catalogue_import import import_catalogue


def main() -> None:
    database_url = os.environ.get("DATABASE_URL")
    app_env = os.environ.get("APP_ENV")
    validate_deployment_target(database_url, app_env)

    with SessionLocal() as db:
        try:
            verify_database_identity(db)
            summary = import_catalogue(db)
        except Exception:
            db.rollback()
            raise

    print(
        "Deployment catalogue initialized: "
        f"created={summary['created']} "
        f"updated={summary['updated']} "
        f"unchanged={summary['unchanged']}"
    )


if __name__ == "__main__":
    main()
