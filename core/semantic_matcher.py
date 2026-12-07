"""
Semantic Resume Matcher
=======================

Uses fastembed (ONNX runtime) for dense-vector semantic matching.
Replaces sentence-transformers / PyTorch — 4-10x faster inference,
~2 GB less RAM, no GPU required.

Two-level embedding cache:
  Level 1 — in-memory LRU (bounded at 512 entries per session)
  Level 2 — disk cache under data/embedding_cache/ (survives restarts)

Cache key: SHA-256 of the full input text.
"""

import re
import threading

# Matches a resume date range like "Nov 2024 – Present", "03/2021 - 11/2024", or "2020 - Present".
# Used purely as a structural anchor to find where each role/employer block
# starts — no date values are parsed or compared, since resumes are written
# newest-first by convention, so document order alone gives recency order.
_DATE_RANGE_RE = re.compile(
    r'((?:[A-Z][a-z]{2,8}\.?\s+\d{4})|(?:(?:0?[1-9]|1[0-2])/\d{4})|(?:(?:19|20)\d{2}))\s*'
    r'(?:[-–—]+|\bto\b)\s*'
    r'(Present|Current|(?:[A-Z][a-z]{2,8}\.?\s+\d{4})|(?:(?:0?[1-9]|1[0-2])/\d{4})|(?:(?:19|20)\d{2}))'
)

import os
import hashlib
import numpy as np
from core.file_utils import extract_text_from_file

_SHARED_LOCK = threading.RLock()
_SHARED_MATCHERS: dict = {}

_CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "embedding_cache")
_CACHE_SCHEMA_VERSION = "v2-fulltext-model-aware"

# Map legacy sentence-transformers model names to fastembed equivalents
_MODEL_ALIASES = {
    "all-MiniLM-L6-v2":             "sentence-transformers/all-MiniLM-L6-v2",
    "all-mpnet-base-v2":             "BAAI/bge-base-en-v1.5",
    "paraphrase-MiniLM-L6-v2":      "sentence-transformers/paraphrase-MiniLM-L6-v2",
}


class SemanticResumeMatcher:
    """
    Dense-vector semantic matcher backed by fastembed ONNX inference.

    Args:
        profiles   (list): Profile dicts from user configuration.
        model_name (str):  FastEmbed model name.  Default is the ONNX-optimized
                           all-MiniLM-L6-v2 (same quality as the PyTorch version,
                           ~4x faster on CPU, ~80 MB download).
    """

    def __init__(self, profiles, model_name="all-MiniLM-L6-v2"):
        self.profiles = profiles
        # Resolve legacy names to fastembed model IDs
        self.model_name = _MODEL_ALIASES.get(model_name, model_name)
        self.model = None
        self.profile_embeddings: dict = {}
        self.profile_chunks: dict = {}
        self._mem_cache: dict = {}
        os.makedirs(_CACHE_DIR, exist_ok=True)
        self._initialize_model()
        self._index_profiles()

    # ── Model loading ─────────────────────────────────────────────────────────

    def _initialize_model(self):
        try:
            from core.embedding_service import model
            print(f"Loading fastembed model: {self.model_name} (ONNX / CPU)...")
            self.model = model(self.model_name)
            print("Fastembed model loaded.")
        except Exception as e:
            print(f"Error loading fastembed model: {e}")

    # ── Embedding + cache ─────────────────────────────────────────────────────

    def _raw_embed(self, text: str) -> np.ndarray:
        if self.model is None:
            raise RuntimeError("Embedding model is not loaded.")
        from core.embedding_service import embed
        return embed(text, self.model_name)

    def _cache_path(self, key: str) -> str:
        return os.path.join(_CACHE_DIR, f"{key}.npy")

    def _embed_cached(self, text: str) -> np.ndarray:
        from core.embedding_service import embed
        return embed(text, self.model_name)

    def _mem_cache_set(self, key: str, vec: np.ndarray):
        """Insert into memory cache; evict oldest entry if over 512."""
        if len(self._mem_cache) >= 512:
            self._mem_cache.pop(next(iter(self._mem_cache)))
        self._mem_cache[key] = vec

    # ── Profile indexing ──────────────────────────────────────────────────────

    @staticmethod
    def _extract_recent_experience(resume_text: str, n: int = 3,
                                    back_chars: int = 100, cap_chars: int = 2500) -> str:
        """Return the N most recent employer/role blocks without generic summary boilerplate."""
        heading_match = re.search(
            r'(?im)^(?:professional|work|relevant)?\s*(?:experience|employment history)\s*:?\s*$',
            resume_text,
        )
        if heading_match:
            idx = heading_match.start()
        else:
            idx = resume_text.upper().find("PROFESSIONAL EXPERIENCE")
            if idx == -1:
                idx = resume_text.upper().find("WORK EXPERIENCE")
            if idx == -1:
                idx = resume_text.upper().find("EMPLOYMENT HISTORY")
            if idx == -1:
                idx = 0
        exp_text = resume_text[idx:]

        matches = list(_DATE_RANGE_RE.finditer(exp_text))
        if not matches:
            return exp_text[:cap_chars].strip()

        blocks = []
        for i, m in enumerate(matches[:n]):
            prev_end = matches[i - 1].end() if i > 0 else 0
            start = max(prev_end, m.start() - back_chars)
            end   = matches[i + 1].start() if i + 1 < len(matches) else min(len(exp_text), m.end() + cap_chars)
            blocks.append(exp_text[start:end].strip())
        return "\n\n".join(blocks)

    @staticmethod
    def _extract_skills_section(resume_text: str, cap_chars: int = 800) -> str:
        """Extract the resume's technical skills/competencies block if present."""
        m = re.search(
            r'(?im)^(?:technical\s+skills(?:\s*(?:&|and)\s*(?:tools|technologies))?|core\s+competencies|tech\s+stack|skills(?:\s*(?:&|and)\s*(?:tools|technologies))?)\s*:?\s*$',
            resume_text,
        )
        if not m:
            return ""
        rest = resume_text[m.end():].lstrip("\r\n")
        next_heading = re.search(
            r'(?im)^(?:(?:professional|work|relevant|career|technical)\s+)*(?:experience|employment history|work history|career history|education|certifications?|projects?|summary)\s*:?\s*$',
            rest,
        )
        block = rest[:next_heading.start()] if next_heading else rest[:cap_chars]
        return block.strip()[:cap_chars]

    @classmethod
    def _build_profile_index_text(cls, resume_text: str) -> str:
        """Combine recent roles (primary signal) with extracted skills (secondary)."""
        recent = cls._extract_recent_experience(resume_text, n=3)
        skills = cls._extract_skills_section(resume_text)
        if skills and skills.lower() not in recent.lower():
            return f"{recent}\n\nSkills:\n{skills}".strip()
        return recent.strip()

    @classmethod
    def _build_profile_chunks(cls, resume_text: str, n: int = 3,
                              back_chars: int = 100, chunk_cap: int = 900) -> list[str]:
        """Split a resume into focused role chunks + technical skills chunk."""
        heading_match = re.search(
            r'(?im)^(?:professional|work|relevant|career)?\s*(?:experience|employment history|work history|career history)\s*:?\s*$',
            resume_text,
        )
        exp_text = resume_text[heading_match.start():] if heading_match else resume_text
        matches = list(_DATE_RANGE_RE.finditer(exp_text))
        chunks = []
        if matches:
            for i, m in enumerate(matches[:n]):
                prev_end = matches[i - 1].end() if i > 0 else 0
                start = max(prev_end, m.start() - back_chars)
                end = matches[i + 1].start() if i + 1 < len(matches) else min(len(exp_text), m.end() + chunk_cap)
                block = exp_text[start:end].strip()[:chunk_cap]
                if len(block) >= 40:
                    chunks.append(block)
        elif exp_text.strip():
            chunks.append(exp_text.strip()[:chunk_cap])

        skills = cls._extract_skills_section(resume_text, cap_chars=800)
        if skills and len(skills) >= 20:
            chunks.append(f"Skills:\n{skills}")
        return chunks

    def _index_profiles(self):
        """Pre-calculates embeddings for all configured resume profiles,
        using each resume's 3 most recent employer/role blocks plus skills."""
        if not self.model:
            return
        self.profile_chunks = {}
        for p in self.profiles:
            if p.get("enabled", True) is False:
                continue
            profile_id = p.get("id")
            file_path  = p.get("file_path")
            if profile_id is None or not file_path or not os.path.exists(file_path):
                continue

            name = p.get("name", "")
            print(f"Indexing profile: {name} (recent 3 roles + skills)...")
            resume_text = extract_text_from_file(file_path)
            index_text  = self._build_profile_index_text(resume_text)
            chunks      = self._build_profile_chunks(resume_text)

            if index_text:
                self.profile_embeddings[profile_id] = self._embed_cached(index_text)
            if chunks:
                self.profile_chunks[profile_id] = [self._embed_cached(ch) for ch in chunks]
            if not index_text and not chunks:
                print(f"Warning: No indexable content for profile '{name}'")

    # ── Scoring ───────────────────────────────────────────────────────────────

    def _encode_query(self, job_query: str) -> np.ndarray:
        return self._embed_cached(job_query)

    def score_job(self, job_title: str, job_description: str) -> list:
        """
        Scores all indexed profiles against a job.
        Returns list of {profile_id, semantic_score}.
        """
        if not self.model or (not self.profile_embeddings and not self.profile_chunks):
            return []
        try:
            from core.ats_intelligence import extract_requirements_excerpt
            focused_desc = extract_requirements_excerpt(job_description, max_chars=1500) or str(job_description or "")[:1500]
        except Exception:
            focused_desc = str(job_description or "")[:1500]
        job_query = f"Job Title: {job_title}\n\nRequirements:\n{focused_desc}"
        query_vec = self._encode_query(job_query)
        results = []
        profile_ids = list(self.profile_chunks.keys() or self.profile_embeddings.keys())
        for profile_id in profile_ids:
            # Vectors from both fastembed and sentence-transformers are L2-normalised
            # so cosine similarity == dot product.
            chunk_vecs = self.profile_chunks.get(profile_id)
            if chunk_vecs:
                sims = sorted((float(np.dot(query_vec, vec)) for vec in chunk_vecs), reverse=True)
                score = (0.65 * sims[0] + 0.35 * sims[1]) if len(sims) >= 2 else sims[0]
            else:
                prof_vec = self.profile_embeddings.get(profile_id)
                score = float(np.dot(query_vec, prof_vec)) if prof_vec is not None else 0.0
            results.append({
                "profile_id":     profile_id,
                "semantic_score": round(score * 100, 2),
            })
        results.sort(key=lambda x: x["semantic_score"], reverse=True)
        return results

    def delete_profile(self, profile_id):
        self.profile_chunks.pop(profile_id, None)
        if profile_id in self.profile_embeddings:
            del self.profile_embeddings[profile_id]
            print(f"Removed semantic embedding for profile {profile_id}")


def get_shared_semantic_matcher(profiles, model_name="all-MiniLM-L6-v2"):
    """Return a cached SemanticResumeMatcher keyed by enabled profile paths + mtimes."""
    enabled = [p for p in (profiles or []) if p.get("enabled", True) is not False]
    sig_items = []
    for p in enabled:
        fp = str(p.get("file_path") or "")
        try:
            st = os.stat(fp)
            fp_sig = (fp, int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            fp_sig = (fp, 0, 0)
        sig_items.append((str(p.get("id")), fp_sig))
    cache_key = (model_name, tuple(sig_items))
    with _SHARED_LOCK:
        cached = _SHARED_MATCHERS.get(cache_key)
        if cached is not None and getattr(cached, "model", None) is not None:
            return cached
        instance = SemanticResumeMatcher(enabled, model_name=model_name)
        if len(_SHARED_MATCHERS) >= 6:
            _SHARED_MATCHERS.clear()
        if getattr(instance, "model", None) is not None:
            _SHARED_MATCHERS[cache_key] = instance
        return instance
