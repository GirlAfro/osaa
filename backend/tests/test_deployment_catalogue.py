from unittest.mock import Mock, patch

import pytest

from app.scripts import import_deployment_catalogue


def test_catalogue_entry_point_requires_the_deployment_target() -> None:
    # FR-09: catalogue initialization is restricted to the deployment database.
    with pytest.raises(RuntimeError, match="deployment demo database"):
        import_deployment_catalogue.validate_deployment_target(
            "postgresql+psycopg://user@other-host:5432/other_db", "production"
        )


def test_catalogue_entry_point_verifies_identity_before_import() -> None:
    # FR-09: catalogue import must verify the connected deployment identity.
    db = Mock()
    context = Mock()
    context.__enter__ = Mock(return_value=db)
    context.__exit__ = Mock(return_value=None)
    with (
        patch.object(import_deployment_catalogue, "SessionLocal", return_value=context),
        patch.object(import_deployment_catalogue, "validate_deployment_target"),
        patch.object(import_deployment_catalogue, "verify_database_identity") as verify,
        patch.object(import_deployment_catalogue, "import_catalogue", return_value={"created": 0, "updated": 0, "unchanged": 0}) as importer,
        patch.dict(import_deployment_catalogue.os.environ, {"DATABASE_URL": "synthetic", "APP_ENV": "production"}),
    ):
        import_deployment_catalogue.main()

    verify.assert_called_once_with(db)
    importer.assert_called_once_with(db)


def test_catalogue_entry_point_rolls_back_when_import_fails() -> None:
    # FR-09: a failed catalogue import must not leave the session pending.
    db = Mock()
    context = Mock()
    context.__enter__ = Mock(return_value=db)
    context.__exit__ = Mock(return_value=None)
    with (
        patch.object(import_deployment_catalogue, "SessionLocal", return_value=context),
        patch.object(import_deployment_catalogue, "validate_deployment_target"),
        patch.object(import_deployment_catalogue, "verify_database_identity"),
        patch.object(import_deployment_catalogue, "import_catalogue", side_effect=RuntimeError("synthetic failure")),
        patch.dict(import_deployment_catalogue.os.environ, {"DATABASE_URL": "synthetic", "APP_ENV": "production"}),
    ):
        with pytest.raises(RuntimeError, match="synthetic failure"):
            import_deployment_catalogue.main()

    db.rollback.assert_called_once_with()
