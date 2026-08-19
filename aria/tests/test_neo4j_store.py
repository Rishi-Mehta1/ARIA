from __future__ import annotations

import uuid

import pytest

from core.database import get_neo4j_driver, init_neo4j_constraints
from graph.models import Entity, EntityType, ExtractionResult, Relation
from graph.neo4j_store import get_neo4j_store
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType, now_utc

pytestmark = pytest.mark.integration


@pytest.fixture
def neo4j_driver():
    driver = get_neo4j_driver()
    if driver is None:
        pytest.skip("Neo4j driver unavailable")
    init_neo4j_constraints()
    return driver


@pytest.fixture
def store(neo4j_driver):
    return get_neo4j_store()


def _doc(doc_id: str) -> DocumentRecord:
    created_at = now_utc()
    return DocumentRecord(
        doc_id=doc_id,
        filename="sample.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.PENDING,
        file_path=None,
        source_url=None,
        size_bytes=100,
        created_at=created_at,
        updated_at=created_at,
        metadata={},
    )


def _result(doc_id: str, chunk_id: str = "chunk_0") -> ExtractionResult:
    source = Entity(name="Openai", entity_type=EntityType.ORGANIZATION, description="AI lab")
    target = Entity(name="Sam Altman", entity_type=EntityType.PERSON, description=None)
    relation = Relation(
        source=source,
        relation="FOUNDED_BY",
        target=target,
        context="OpenAI was founded by Sam Altman.",
        chunk_id=chunk_id,
        doc_id=doc_id,
    )
    return ExtractionResult(
        doc_id=doc_id,
        chunk_id=chunk_id,
        entities=[source, target],
        relations=[relation],
        extraction_ms=10,
        llm_model="openai/gpt-oss-120b:free",
    )


def _cleanup_doc(driver, doc_id: str) -> None:
    with driver.session() as session:
        session.run("MATCH ()-[r:RELATES_TO {doc_id: $doc_id}]->() DELETE r", {"doc_id": doc_id})
        session.run("MATCH (d:Document {doc_id: $doc_id})-[m:MENTIONS]->() DELETE m", {"doc_id": doc_id})
        session.run("MATCH (d:Document {doc_id: $doc_id}) DELETE d", {"doc_id": doc_id})
        session.run("MATCH (e:Entity) WHERE NOT (e)--() DELETE e")


def test_upsert_document_node(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)

    store.upsert_document_node(_doc(doc_id))

    with neo4j_driver.session() as session:
        row = session.run(
            """
            MATCH (d:Document {doc_id: $doc_id})
            RETURN d.doc_id AS doc_id, d.filename AS filename, d.doc_type AS doc_type
            """,
            {"doc_id": doc_id},
        ).single()

    assert row is not None
    assert row["doc_id"] == doc_id
    assert row["filename"] == "sample.txt"


def test_upsert_entities_creates_nodes(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))

    store.upsert_entities_and_relations([_result(doc_id)])

    with neo4j_driver.session() as session:
        count = session.run(
            "MATCH (e:Entity) WHERE e.name IN ['Openai', 'Sam Altman'] RETURN count(e) AS total"
        ).single()["total"]
    assert int(count) == 2


def test_upsert_relations_creates_edges(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))

    store.upsert_entities_and_relations([_result(doc_id)])

    with neo4j_driver.session() as session:
        count = session.run(
            """
            MATCH (s:Entity {name: 'Openai'})-[r:RELATES_TO {type: 'FOUNDED_BY', doc_id: $doc_id}]->(t:Entity {name: 'Sam Altman'})
            RETURN count(r) AS total
            """,
            {"doc_id": doc_id},
        ).single()["total"]
    assert int(count) == 1


def test_mentions_relationship_created(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))

    store.upsert_entities_and_relations([_result(doc_id)])

    with neo4j_driver.session() as session:
        count = session.run(
            """
            MATCH (d:Document {doc_id: $doc_id})-[m:MENTIONS]->(:Entity)
            RETURN count(m) AS total
            """,
            {"doc_id": doc_id},
        ).single()["total"]

    assert int(count) >= 1


def test_upsert_idempotent(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))

    result = _result(doc_id)
    store.upsert_entities_and_relations([result])
    store.upsert_entities_and_relations([result])

    with neo4j_driver.session() as session:
        entity_count = session.run(
            "MATCH (e:Entity) WHERE e.name IN ['Openai', 'Sam Altman'] RETURN count(e) AS total"
        ).single()["total"]
        relation_count = session.run(
            """
            MATCH (:Entity {name: 'Openai'})-[r:RELATES_TO {type: 'FOUNDED_BY', doc_id: $doc_id}]->(:Entity {name: 'Sam Altman'})
            RETURN count(r) AS total
            """,
            {"doc_id": doc_id},
        ).single()["total"]

    assert int(entity_count) == 2
    assert int(relation_count) == 1


def test_delete_document_graph(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))
    store.upsert_entities_and_relations([_result(doc_id)])

    deleted = store.delete_document_graph(doc_id)

    with neo4j_driver.session() as session:
        doc_count = session.run(
            "MATCH (d:Document {doc_id: $doc_id}) RETURN count(d) AS total",
            {"doc_id": doc_id},
        ).single()["total"]
        relation_count = session.run(
            "MATCH ()-[r:RELATES_TO {doc_id: $doc_id}]->() RETURN count(r) AS total",
            {"doc_id": doc_id},
        ).single()["total"]

    assert deleted >= 1
    assert int(doc_count) == 0
    assert int(relation_count) == 0


def test_get_entity_returns_relations(store, neo4j_driver) -> None:
    doc_id = f"doc-{uuid.uuid4()}"
    _cleanup_doc(neo4j_driver, doc_id)
    store.upsert_document_node(_doc(doc_id))

    source = Entity(name="Openai", entity_type=EntityType.ORGANIZATION, description="AI lab")
    mid = Entity(name="Sam Altman", entity_type=EntityType.PERSON, description=None)
    target = Entity(name="Y Combinator", entity_type=EntityType.ORGANIZATION, description=None)

    rel1 = Relation(
        source=source,
        relation="FOUNDED_BY",
        target=mid,
        context="OpenAI founded by Sam Altman",
        chunk_id="c1",
        doc_id=doc_id,
    )
    rel2 = Relation(
        source=mid,
        relation="ASSOCIATED_WITH",
        target=target,
        context="Sam Altman associated with Y Combinator",
        chunk_id="c2",
        doc_id=doc_id,
    )

    result = ExtractionResult(
        doc_id=doc_id,
        chunk_id="c1",
        entities=[source, mid, target],
        relations=[rel1, rel2],
        extraction_ms=12,
        llm_model="openai/gpt-oss-120b:free",
    )
    store.upsert_entities_and_relations([result])

    payload = store.get_entity("Sam Altman")

    assert payload is not None
    assert payload["entity"]["name"] == "Sam Altman"
    assert len(payload["relations"]) >= 2
