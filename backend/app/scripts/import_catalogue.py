from app.database import SessionLocal
from app.services.catalogue_import import import_catalogue


def main() -> None:
    with SessionLocal() as db:
        summary = import_catalogue(db)
    print("created={created} updated={updated} unchanged={unchanged}".format(**summary))


if __name__ == "__main__":
    main()
