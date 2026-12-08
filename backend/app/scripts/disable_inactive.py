from app.database import SessionLocal
from app.services.account_security import disable_inactive_users


def main() -> None:
    with SessionLocal() as db:
        print(f"Disabled {disable_inactive_users(db)} inactive users")


if __name__ == "__main__":
    main()
