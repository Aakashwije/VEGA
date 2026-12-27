"""Unit tests for document indexing, search and the brain's use of passages (embeddings faked)."""

import pytest
from vega import documents
from vega.config import load_config
from vega.tools import Toolbox

from test_semantic import KeywordEmbedder

LEASE = """RESIDENTIAL LEASE AGREEMENT

1. RENT
Monthly rent is LKR 185,000, payable by the 5th.

2. PETS
One small cat or dog under 10 kg is allowed with written consent.

3. NOTICE
Either party may end this lease with sixty days' written notice."""


def test_chunk_packs_paragraphs_with_overlap():
    paras = [f"Paragraph {i} " + "word " * 30 for i in range(8)]
    chunks = documents.chunk("\n\n".join(paras), size=400, overlap=60)
    assert len(chunks) > 1
    assert all(len(c) <= 400 + 60 + 2 for c in chunks)
    assert "Paragraph 0" in chunks[0] and "Paragraph 7" in chunks[-1]
    # Each chunk after the first starts with the tail of the previous one.
    assert chunks[1].split("\n\n")[0] in chunks[0]


def test_chunk_hard_wraps_huge_paragraphs_at_word_boundaries():
    chunks = documents.chunk("lorem " * 500, size=300, overlap=50)
    assert all(len(c) <= 300 + 50 + 2 for c in chunks)
    assert all(not c.endswith("lor") for c in chunks)
    assert documents.chunk("   \n\n  ") == []


def test_extract_text_and_unsupported(tmp_path):
    md = tmp_path / "notes.md"
    md.write_text("# Hi\n\nThere")
    assert documents.extract_text(md) == "# Hi\n\nThere"
    with pytest.raises(ValueError, match="isn't supported"):
        documents.extract_text(tmp_path / "photo.heic")


@pytest.fixture
def store(tmp_memory, tmp_path):
    return documents.DocumentStore(tmp_memory, KeywordEmbedder(), tmp_path / "documents")


def test_add_file_search_and_delete(store, tmp_path):
    lease = tmp_path / "lease.txt"
    lease.write_text(LEASE)
    doc = store.add_file(lease)
    assert doc["status"] == "ready" and doc["chunks"] >= 1 and doc["name"] == "lease.txt"

    [hit] = store.search("can I keep a cat?", k=1)
    assert hit["name"] == "lease.txt" and "cat or dog" in hit["text"]
    out = documents.format_hits("cat", [hit])
    assert "[lease.txt, part 1]" in out and "name the document" in out

    assert store.memory.delete_document(doc["id"])
    assert store.search("cat") == [] and not store.memory.has_documents()


def test_failed_files_are_recorded_not_half_indexed(store, tmp_path):
    empty = tmp_path / "scan.txt"
    empty.write_text("   ")
    with pytest.raises(ValueError, match="no readable text"):
        store.add_file(empty)
    [doc] = store.memory.documents()
    assert doc["status"] == "failed" and "no readable text" in doc["error"]
    assert store.memory.chunk_vectors() == []

    with pytest.raises(ValueError, match="isn't a file"):
        store.add_file(tmp_path / "missing.pdf")
    big = tmp_path / "big.txt"
    big.write_bytes(b"x" * (documents.MAX_FILE_BYTES + 1))
    with pytest.raises(ValueError, match="over"):
        store.add_file(big)


def test_add_folder_skips_hidden_and_build_dirs(store, tmp_path):
    root = tmp_path / "docs"
    (root / "sub").mkdir(parents=True)
    (root / "node_modules").mkdir()
    (root / ".git").mkdir()
    (root / "a.md").write_text("coffee notes")
    (root / "sub" / "b.txt").write_text("tea notes")
    (root / "sub" / "c.png").write_bytes(b"\x89PNG")
    (root / "node_modules" / "x.md").write_text("ignore")
    (root / ".git" / "y.txt").write_text("ignore")
    (root / "empty.txt").write_text("")
    results = store.add_folder(root)
    assert sorted(r["name"] for r in results) == ["a.md", "empty.txt", "sub/b.txt"]
    assert [r["status"] for r in results if r["name"] == "empty.txt"] == ["failed"]


def test_save_upload_sanitises_and_never_overwrites(store):
    a = store.save_upload("../../etc/pass wd?.txt", b"one")
    b = store.save_upload("../../etc/pass wd?.txt", b"two")
    assert a.parent == store.files_dir and a.name == "pass wd_.txt"
    assert b != a and a.read_bytes() == b"one" and b.read_bytes() == b"two"


def test_document_tools(store, tmp_path, tmp_memory):
    lease = tmp_path / "lease.txt"
    lease.write_text(LEASE)
    asked = []
    tb = Toolbox(tmp_memory, confirm=lambda tool, detail: asked.append(tool) or True,
                 cloud_available=False, docs=store)
    assert "Added lease.txt" in tb.call("add_document", {"path": str(lease)})
    assert asked == ["add_document"], "reading files from disk needs approval"
    assert "cat or dog" in tb.call("search_documents", {"query": "cat"})

    no_docs = Toolbox(tmp_memory, confirm=lambda *_: True, cloud_available=False,
                      docs=documents.DocumentStore(tmp_memory, None, tmp_path))
    assert "search_documents" not in no_docs.tools


def test_brain_adds_matching_passages_to_the_prompt(tmp_path, monkeypatch):
    from vega import brain as brain_mod

    monkeypatch.setenv("VEGA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(brain_mod, "make_cloud", lambda cfg: None)
    b = brain_mod.Brain(load_config(), confirm=lambda *_: False)
    b.embedder = b.docs.embedder = KeywordEmbedder()
    assert b.document_passages("can I keep a cat?") == [], "no documents yet"

    lease = tmp_path / "lease.txt"
    lease.write_text(LEASE)
    b.docs.add_file(lease)
    assert "cat or dog" in b.context_note("can I keep a cat?")
    assert "Passages from the user's own documents" not in b.context_note("hello there")
    assert "cat or dog" not in b.system_prompt(), "passages vary per request, so they stay out of the fixed part"
