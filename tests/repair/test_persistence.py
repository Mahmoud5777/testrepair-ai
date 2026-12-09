from alembic import command
from sqlalchemy import URL, create_engine, text

from testrepair.persistence import AnalysisStore
from testrepair.persistence.database import migration_config


def test_upgrade_from_milestone_six_preserves_legacy_patches_and_validations(tmp_path):
    storage = tmp_path / "history"
    with AnalysisStore(storage) as store:
        analysis = store.create_analysis(tmp_path / "external", language="python")
        artifact = store.add_artifact(analysis, filename="historic.diff", content="recorded diff", kind="patch")
        patch = store.record_patch(analysis, artifact_id=artifact, patch_type="test_patch")
        validation = store.record_validation(analysis, patch_id=patch, status="passed")
    engine = create_engine(URL.create("sqlite", database=str(storage / "testrepair.db")))
    with engine.begin() as connection:
        command.downgrade(migration_config(connection), "0002")
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002"
    engine.dispose()
    with AnalysisStore(storage) as store:
        saved = store.get_analysis(analysis)
        assert saved["patches"][0]["id"] == patch and saved["patches"][0]["details"] == {}
        assert saved["validations"][0]["id"] == validation and saved["validations"][0]["details"] == {}
        assert store.read_artifact(analysis, artifact, max_bytes=64) == b"recorded diff"
