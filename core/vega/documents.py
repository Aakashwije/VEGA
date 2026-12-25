"""Chat with your documents: index PDFs and text files, then search them by meaning.

Files are split into overlapping chunks, embedded with the same Ollama model
as memory search, and stored in vega.db. Nothing leaves the Mac.
"""

import re
import threading
import time
from pathlib import Path

from . import semantic
from .memory import Memory

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".yaml", ".yml", ".toml",
                 ".html", ".htm", ".py", ".js", ".ts", ".tsx", ".swift", ".java", ".go", ".rs",
                 ".c", ".h", ".cpp", ".sh", ".sql", ".log", ".tex"}
SUPPORTED = TEXT_SUFFIXES | {".pdf"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", ".build"}
MAX_FILE_BYTES = 25 * 2**20
MAX_FOLDER_FILES = 300
CHUNK_CHARS = 900
OVERLAP_CHARS = 150
EMBED_BATCH = 32
RESULT_CHARS = 700


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = []
        for i, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[page {i}]\n{text}")
        return "\n\n".join(pages)
    if suffix in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"{path.suffix or 'that file type'} isn't supported (PDF or text files only)")


def chunk(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Pack paragraphs into ~`size`-char chunks; each starts with the tail of the one before."""
    text = re.sub(r"[ \t]+", " ", text)
    pieces = []
    for para in (p.strip() for p in re.split(r"\n\s*\n", text)):
        while len(para) > size:  # hard-wrap a huge paragraph at a word boundary
            cut = para.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            pieces.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            pieces.append(para)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if current and len(current) + 2 + len(piece) > size:
            chunks.append(current)
            tail = current[-overlap:]
            tail = tail.split(" ", 1)[-1] if " " in tail else tail
            current = f"{tail}\n\n{piece}"
        else:
            current = f"{current}\n\n{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks


class DocumentStore:
    def __init__(self, memory: Memory, embedder: semantic.Embedder | None, files_dir: Path):
        self.memory = memory
        self.embedder = embedder
        self.files_dir = files_dir
        self._lock = threading.Lock()  # one indexing job at a time keeps Ollama responsive

    # ---- indexing ------------------------------------------------------------
    def add_file(self, path: Path, name: str | None = None) -> dict:
        path = Path(path).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"{path} isn't a file")
        if path.suffix.lower() not in SUPPORTED:
            raise ValueError(f"{path.suffix or 'that file type'} isn't supported (PDF or text files only)")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"{path.name} is over {MAX_FILE_BYTES >> 20} MB")
        if not self.embedder:
            raise ValueError("document search needs VEGA_EMBED_MODEL (e.g. nomic-embed-text)")
        name = name or path.name
        doc_id = self.memory.add_document(name, str(path))
        try:
            with self._lock:
                text = extract_text(path)
                pieces = chunk(text)
                if not pieces:
                    raise ValueError(f"no readable text in {name} (a scanned PDF needs OCR first)")
                for start in range(0, len(pieces), EMBED_BATCH):
                    batch = pieces[start:start + EMBED_BATCH]
                    vectors = self.embedder.embed([f"{name}\n{p}" for p in batch])
                    self.memory.add_chunks(doc_id, start, batch, [semantic.pack(v) for v in vectors])
                self.memory.finish_document(doc_id, len(text), len(pieces))
        except Exception as e:
            self.memory.fail_document(doc_id, str(e)[:300])
            raise
        return self.memory.document(doc_id)

    def add_folder(self, folder: Path) -> list[dict]:
        folder = Path(folder).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError(f"{folder} isn't a folder")
        files = []
        for p in sorted(folder.rglob("*")):
            if any(part in SKIP_DIRS or part.startswith(".") for part in p.relative_to(folder).parts):
                continue
            if p.is_file() and p.suffix.lower() in SUPPORTED:
                files.append(p)
            if len(files) >= MAX_FOLDER_FILES:
                break
        results = []
        for p in files:
            try:
                results.append(self.add_file(p, name=str(p.relative_to(folder))))
            except Exception as e:  # keep going; the failure is recorded on the document
                results.append({"name": str(p.relative_to(folder)), "status": "failed", "error": str(e)})
        return results

    def save_upload(self, name: str, data: bytes) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name).name).strip() or "document"
        self.files_dir.mkdir(parents=True, exist_ok=True)
        dest = self.files_dir / safe
        if dest.exists():
            dest = self.files_dir / f"{dest.stem}-{int(time.time())}{dest.suffix}"
        dest.write_bytes(data)
        return dest

    # ---- search ---------------------------------------------------------------
    def search(self, query: str, k: int = 5) -> list[dict]:
        if not self.embedder or not query.strip():
            return []
        rows = self.memory.chunk_vectors()
        if not rows:
            return []
        [q] = self.embedder.embed([query], kind="query")
        by_id = {r["id"]: r for r in rows}
        ranked = semantic.rank(q, [(r["id"], semantic.unpack(r["embedding"])) for r in rows], k)
        return [{**{key: by_id[cid][key] for key in ("doc_id", "name", "ord", "text")}, "score": round(score, 3)}
                for score, cid in ranked]


def _passage(h: dict) -> str:
    text = h["text"] if len(h["text"]) <= RESULT_CHARS else h["text"][:RESULT_CHARS].rsplit(" ", 1)[0] + " …"
    return f"[{h['name']}, part {h['ord'] + 1}]\n{text}"


def format_context(hits: list[dict]) -> str:
    """Passages added to the system prompt when the request matches the user's documents."""
    return ("Passages from the user's own documents that may relate to this request. If they "
            "answer it, answer from them and name the document; otherwise ignore them.\n\n"
            + "\n\n".join(_passage(h) for h in hits))


def format_hits(query: str, hits: list[dict]) -> str:
    if not hits:
        return (f"Nothing in the user's documents matches '{query}'. "
                "Say so, and offer to add the right file.")
    lines = [f"From the user's documents, best matches for '{query}':", *(_passage(h) for h in hits)]
    lines.append("Answer from these passages and name the document. If they don't answer it, say so.")
    return "\n\n".join(lines)
