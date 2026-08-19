from pathlib import Path

import pytest

from core.config import settings
from core.database import (
    close_neo4j_driver,
    get_neo4j_driver,
    get_qdrant_client,
    init_local_storage,
    init_neo4j_constraints,
    init_qdrant_collections,
)


def test_qdrant_client_and_collection_exists() -> None:
    init_qdrant_collections()
    client = get_qdrant_client()

    assert client is not None
    assert client.collection_exists(settings.QDRANT_COLLECTION_NAME)


@pytest.mark.integration
def test_neo4j_driver_connectivity() -> None:
    init_neo4j_constraints()
    driver = get_neo4j_driver()

    assert driver is not None
    driver.verify_connectivity()
    close_neo4j_driver()


def test_local_storage_directories_exist() -> None:
    init_local_storage()

    uploads = Path(settings.LOCAL_STORAGE_PATH)
    tmp = Path(settings.LOCAL_TMP_PATH)

    assert uploads.exists()
    assert uploads.is_dir()
    assert tmp.exists()
    assert tmp.is_dir()
