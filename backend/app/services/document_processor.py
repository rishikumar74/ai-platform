"""Text extraction (PDF / TXT / DOCX) and chunking."""
import re
from pathlib import Path

ALLOWED_TYPES = {"pdf", "txt", "docx"}


class ExtractionError(Exception):
    pass


def extract_text(path: Path, file_type: str) -> str:
    try:
        if file_type == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    raise ExtractionError("This PDF is password protected.")
            pages = [(page.extract_text() or "") for page in reader.pages]
            # PDFs break lines at the page width; re-join lines that do not end a sentence.
            pages = [re.sub(r"(?<![.!?:;\n])\n(?!\n)", " ", p) for p in pages]
            text = "\n\n".join(pages)
        elif file_type == "docx":
            import docx

            d = docx.Document(str(path))
            parts = [p.text for p in d.paragraphs]
            for table in d.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
            text = "\n".join(parts)
        elif file_type == "txt":
            raw = path.read_bytes()
            for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
        else:
            raise ExtractionError(f"Unsupported file type: {file_type}")
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"Could not read the file ({exc.__class__.__name__}). Is it a valid {file_type.upper()}?")

    text = clean_text(text)
    if len(text) < 20:
        raise ExtractionError(
            "No readable text was found in this file. Scanned/image-only PDFs need OCR, which is not supported."
        )
    return text


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 150) -> list[str]:
    """Split text into ~chunk_size character chunks on paragraph/sentence boundaries,
    with `overlap` characters carried over so context is not lost at chunk edges."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    units: list[str] = []
    for p in paragraphs:
        if len(p) <= chunk_size:
            units.append(p)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", p)
        for s in sentences:
            while len(s) > chunk_size:  # very long sentence: hard split
                units.append(s[:chunk_size])
                s = s[chunk_size - overlap :]
            if s:
                units.append(s)

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n{unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            # start the overlap at a word boundary
            if " " in tail:
                tail = tail[tail.index(" ") + 1 :]
            current = f"{tail}\n{unit}".strip() if tail else unit
            if len(current) > chunk_size:
                current = unit
        else:
            current = unit
    if current:
        chunks.append(current)
    return chunks
