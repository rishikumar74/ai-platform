"""Embedding providers.

* local : sentence-transformers model (default all-MiniLM-L6-v2, 384 dims). Downloaded once
          from HuggingFace on first use, then runs fully offline on the CPU.
* hash  : dependency-free hashed bag-of-words vectors. Used automatically as a fallback when the
          local model cannot be loaded (e.g. no internet on first run), so the app never crashes.
"""
import logging
import re
import threading
import zlib

import numpy as np

from ..config import get_settings

log = logging.getLogger(__name__)

_STOPWORDS = set(
    "a an and are as at be by for from has have how i in is it its of on or that the this to was were what when "
    "where which who why will with you your do does can could should would our we they them their there these those "
    "about into than then so if not no yes but also all any each more most other some such only own same too very".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class HashEmbedder:
    dim = 1024

    @property
    def signature(self) -> str:
        return f"hash:{self.dim}"

    def _tokens(self, text: str) -> list[str]:
        words = [w for w in _TOKEN_RE.findall(text.lower()) if w not in _STOPWORDS and len(w) > 1]
        # light stemming so "tasks"/"task", "deadlines"/"deadline" match
        words = [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w for w in words]
        return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype="float32")
        for row, text in enumerate(texts):
            counts: dict[int, float] = {}
            for tok in self._tokens(text):
                h = zlib.crc32(tok.encode("utf-8"))
                idx = h % self.dim
                sign = 1.0 if (h >> 16) & 1 else -1.0
                weight = 0.6 if "_" in tok else 1.0
                counts[idx] = counts.get(idx, 0.0) + sign * weight
            for idx, val in counts.items():
                out[row, idx] = np.sign(val) * (1.0 + np.log(abs(val))) if val else 0.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms


class LocalEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # heavy import, done lazily

        self.model_name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        self.dim = int(self.model.get_sentence_embedding_dimension())

    @property
    def signature(self) -> str:
        return f"local:{self.model_name}:{self.dim}"

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype="float32")


_embedder = None
_lock = threading.Lock()
_fallback_reason = ""


def get_embedder():
    global _embedder, _fallback_reason
    if _embedder is not None:
        return _embedder
    with _lock:
        if _embedder is not None:
            return _embedder
        settings = get_settings()
        if settings.embedding_provider.lower() == "local":
            try:
                log.info("Loading embedding model %s (first run downloads it)...", settings.embedding_model)
                _embedder = LocalEmbedder(settings.embedding_model)
                log.info("Embedding model ready (%s dims)", _embedder.dim)
                return _embedder
            except Exception as exc:  # ImportError, network error, corrupt cache...
                _fallback_reason = f"{exc.__class__.__name__}: {str(exc)[:200]}"
                log.warning("Could not load local embedding model, falling back to hash embeddings. %s", _fallback_reason)
        _embedder = HashEmbedder()
        return _embedder


def embedder_info() -> dict:
    e = get_embedder()
    return {"provider": e.signature.split(":")[0], "signature": e.signature, "dim": e.dim, "fallback_reason": _fallback_reason}


def embed_texts(texts: list[str]) -> np.ndarray:
    return get_embedder().embed(texts)
