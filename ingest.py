"""Build the knowledge base: sources/text -> section chunks -> Qdrant. Run once (stop the backend first).

    uv run python fetch_sources.py     first: download the IIUC pages into sources/text/ (already done once)
    uv run python ingest.py            add / update every document listed in sources/SOURCES.md
    uv run python ingest.py --reset    drop the collection and rebuild it

Every chunk stays inside one "## " section, so a citation can name the section ("RULES 3.3 Workload Policy").
Chunk ids are deterministic (doc + section + index), so running it twice does not duplicate anything.
"""
import re
import sys
import uuid

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config
import rag


def read_index() -> list[dict]:
    """The rows of the table in sources/SOURCES.md."""
    rows = []
    for line in (config.SOURCES / "SOURCES.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4 and cells[0] not in ("id", "") and not set(cells[0]) <= {"-"}:
            rows.append({"doc_id": cells[0], "title": cells[1], "url": cells[2], "about": cells[3]})
    return rows


def load_sections(doc_id: str) -> list[tuple[str, str]]:
    """[(section heading, text)] of one document; the text before the first heading is 'Introduction'."""
    path = config.SOURCES / "text" / f"{doc_id}.md"
    if not path.exists():
        raise FileNotFoundError(f"{doc_id}: no sources/text/{doc_id}.md. Run `uv run python fetch_sources.py {doc_id}`")
    parts = re.split(r"^## (.+)$", path.read_text(encoding="utf-8"), flags=re.M)
    sections = [("Introduction", parts[0])] + [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts), 2)]
    return [(title, text) for title, text in sections if len(text.strip()) >= 40]


def chunk_source(row: dict) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP)
    docs = []
    for n, (section, text) in enumerate(load_sections(row["doc_id"])):
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        for i, piece in enumerate(splitter.split_text(text)):        # never crosses a section
            docs.append(Document(page_content=f"{section}\n{piece}", metadata={
                "doc_id": row["doc_id"], "doc_title": row["title"], "url": row["url"], "section": section,
                "chunk_id": f"{row['doc_id']}:s{n}:{i}"}))
    return docs


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


def main(reset: bool = False) -> None:
    client = rag.shared_client()
    name = rag.collection_name()
    if reset and client.collection_exists(name):
        client.delete_collection(name)
    store = rag.vector_store(client)
    total = 0
    for row in read_index():
        docs = chunk_source(row)
        ids = [point_id(d.metadata["chunk_id"]) for d in docs]
        have = {p.id for p in client.retrieve(name, ids)}      # resumable: skip chunks already stored
        docs = [d for d, i in zip(docs, ids) if i not in have]
        for start in range(0, len(docs), 25):          # small batches, kind to rate limits
            batch = docs[start:start + 25]
            rag.patient(lambda: store.add_documents(batch, ids=[point_id(d.metadata["chunk_id"]) for d in batch]))
        total += len(docs)
        print(f"{row['doc_id']:16} {len(docs):4} new chunks", flush=True)
    print(f"done: {total} chunks added to {name}")
    rag.close_shared()


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
