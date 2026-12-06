"""The knowledge base: one door for ingest.py, the graph, the evaluation and the tests.

    embeddings()            OpenAI if OPENAI_API_KEY is set, otherwise Gemini (768 dims)
    collection_name()       "iiuc_handbook__<embedding model>": vectors from two models never mix
    shared_client()         the one embedded Qdrant client this process uses
    close_shared()          release the folder (embedded Qdrant allows one process at a time)
    vector_store()          LangChain's view of the collection
    search(query, k, doc_id)   -> list[Chunk], optionally from one document
"""
import os
import threading
import time
from functools import lru_cache

from langchain.embeddings import init_embeddings
from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

import config

Chunk = dict  # {chunk_id, doc_id, doc_title, url, section, text}


@lru_cache
def embeddings():
    if os.getenv("OPENAI_API_KEY"):
        return init_embeddings(f"openai:{config.OPENAI_EMBED}")
    return init_embeddings(f"google_genai:{config.GEMINI_EMBED}",
                           output_dimensionality=config.GEMINI_EMBED_DIM)


def collection_name() -> str:
    if os.getenv("OPENAI_API_KEY"):
        return f"{config.COLLECTION}__{config.OPENAI_EMBED}"
    return f"{config.COLLECTION}__{config.GEMINI_EMBED}-{config.GEMINI_EMBED_DIM}"


_client: QdrantClient | None = None
_lock = threading.Lock()


def shared_client() -> QdrantClient:
    global _client
    with _lock:
        if _client is None:
            config.QDRANT_PATH.mkdir(parents=True, exist_ok=True)
            _client = QdrantClient(path=str(config.QDRANT_PATH))
    return _client


def close_shared() -> None:
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None


def patient(call, tries: int = 20):
    """Run call(); if Gemini's free-tier embedding quota (100 requests a minute) is used up, wait a
    minute and try again. Embedding calls are safe to repeat."""
    for attempt in range(1, tries + 1):
        try:
            return call()
        except Exception as err:
            if "RESOURCE_EXHAUSTED" not in str(err) or attempt == tries:
                raise
            wait = 300 if "PerDay" in str(err) else 60      # a daily limit needs a longer rest
            print(f"   embedding quota reached, waiting {wait} s...", flush=True)
            time.sleep(wait)


def ensure_collection(client: QdrantClient) -> None:
    name = collection_name()
    if not client.collection_exists(name):
        size = len(patient(lambda: embeddings().embed_query("probe")))
        client.create_collection(
            name, vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE))


def vector_store(client: QdrantClient | None = None) -> QdrantVectorStore:
    client = client or shared_client()
    ensure_collection(client)
    return QdrantVectorStore(client=client, collection_name=collection_name(),
                             embedding=embeddings())


@lru_cache
def index() -> dict[str, dict]:
    """doc_id -> row of sources/SOURCES.md (title, url), so a renamed document needs no re-embedding."""
    from ingest import read_index          # imported here: ingest itself imports rag
    return {row["doc_id"]: row for row in read_index()}


def to_chunk(doc: Document) -> Chunk:
    m = doc.metadata
    row = index().get(m["doc_id"], {})
    return {"chunk_id": m["chunk_id"], "doc_id": m["doc_id"], "doc_title": row.get("title", m["doc_title"]),
            "url": row.get("url", m.get("url")), "section": m["section"], "text": doc.page_content}


def search(query: str, k: int = config.RETRIEVE_K, doc_id: str | None = None) -> list[Chunk]:
    """Nearest passages, optionally only from one document (CURRICULUM, RULES, CREDIT_TRANSFER, FEES_WAIVER)."""
    flt = models.Filter(must=[models.FieldCondition(key="metadata.doc_id", match=models.MatchValue(value=doc_id))]) \
        if doc_id else None
    docs = patient(lambda: vector_store().similarity_search(query, k=k, filter=flt))
    return [to_chunk(d) for d in docs]
