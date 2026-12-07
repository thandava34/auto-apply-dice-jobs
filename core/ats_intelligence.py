"""Deterministic ATS analysis shared by Dice and Nvoids.

This module never edits resumes, calls a network service, or invents candidate
facts.  It produces explainable metadata that the evidence selector can use for
ranking and review decisions.
"""
from __future__ import annotations

import re
from collections import Counter


ROLE_FAMILIES = (
    "data_engineering", "ai_ml", "genai", "analytics",
    "cloud_platform", "software_engineering", "general",
)
ROLE_LABELS = {
    "data_engineering": "Data Engineering",
    "ai_ml": "AI / Machine Learning",
    "genai": "Generative AI",
    "analytics": "Data Analytics / BI",
    "cloud_platform": "Cloud / Data Platform",
    "software_engineering": "Software Engineering",
    "general": "General / Unclassified",
}

_ROLE_SIGNALS = {
    "genai": {
        "generative ai": 6, "genai": 6, "large language model": 5,
        "llm": 4, "rag": 5, "langchain": 4, "langgraph": 4,
        "llamaindex": 4, "agentic": 5, "mcp": 4, "model context protocol": 4,
        "prompt engineering": 3, "vector database": 3, "bedrock": 3,
        "azure openai": 3, "vertex ai": 3, "vllm": 3, "fine-tuning": 3,
    },
    "ai_ml": {
        "machine learning": 6, "ml engineer": 6, "data scientist": 5,
        "deep learning": 4, "pytorch": 3, "tensorflow": 3,
        "scikit-learn": 3, "mlops": 4, "nlp": 3, "ray": 2,
    },
    "data_engineering": {
        "data engineer": 7, "etl": 4, "elt": 4, "data pipeline": 4,
        "spark": 3, "pyspark": 3, "airflow": 3, "kafka": 3,
        "data warehouse": 3, "databricks": 3, "snowflake": 3,
        "dbt": 3, "iceberg": 3, "delta lake": 3, "dagster": 3,
        "prefect": 3, "flink": 3, "bigquery": 3, "redshift": 3,
        "synapse": 3, "data factory": 3, "glue": 3, "fabric": 3,
        "snowpark": 3, "informatica": 3, "trino": 3, "polars": 3,
    },
    "analytics": {
        "data analyst": 7, "business intelligence": 5, "analytics": 4,
        "power bi": 4, "tableau": 4, "looker": 4, "omni": 4,
        "semantic modeling": 4, "dashboard": 3, "reporting": 2,
    },
    "cloud_platform": {
        "cloud engineer": 6, "platform engineer": 6, "cloud platform": 5,
        "terraform": 4, "kubernetes": 4, "devops": 4, "sre": 4,
        "docker": 3, "helm": 3, "argocd": 3, "ci/cd": 3,
        "aws": 2, "azure": 2, "gcp": 2,
    },
    "software_engineering": {
        "software engineer": 7, "backend": 4, "full stack": 4,
        "java": 2, "spring boot": 3, "python developer": 4, "microservices": 3,
        "rest api": 3, "fastapi": 3, "django": 3, "react": 2, "angular": 2,
        "typescript": 2, "node.js": 2, "graphql": 2,
    },
}

ROLE_COMPATIBILITY = {
    ("genai", "ai_ml"): 0.75,
    ("ai_ml", "genai"): 0.70,
    ("data_engineering", "analytics"): 0.60,
    ("analytics", "data_engineering"): 0.55,
    ("data_engineering", "cloud_platform"): 0.50,
    ("cloud_platform", "data_engineering"): 0.45,
    ("data_engineering", "ai_ml"): 0.45,
    ("ai_ml", "data_engineering"): 0.40,
    ("genai", "software_engineering"): 0.45,
    ("software_engineering", "genai"): 0.35,
    ("ai_ml", "software_engineering"): 0.40,
    ("software_engineering", "ai_ml"): 0.35,
    ("data_engineering", "software_engineering"): 0.35,
    ("software_engineering", "data_engineering"): 0.30,
    ("cloud_platform", "software_engineering"): 0.40,
    ("software_engineering", "cloud_platform"): 0.35,
}


def role_compatibility(job_family: str, candidate_family: str) -> float:
    """Return bounded compatibility score in [0.0, 1.0] across role families."""
    jf = str(job_family or "general").strip().lower() or "general"
    cf = str(candidate_family or "general").strip().lower() or "general"
    if jf == cf and jf != "general":
        return 1.0
    if jf == "general" or cf == "general":
        return 0.25
    return float(ROLE_COMPATIBILITY.get((jf, cf), 0.10))

_SECTION_PATTERNS = {
    "required": re.compile(r"\b(required|minimum qualifications?|must[- ]?have|mandatory)\b", re.I),
    "preferred": re.compile(r"\b(preferred|nice[- ]?to[- ]?have|desirable|a plus)\b", re.I),
    "responsibilities": re.compile(r"\b(responsibilities|what you(?:'|’)ll do|duties)\b", re.I),
    "benefits": re.compile(r"\b(benefits|what we offer|compensation|equal opportunity)\b", re.I),
}

_NOISE = re.compile(
    r"(?:https?://|\S+@\S+|\b(?:apply now|share this job|job id|view similar jobs|"
    r"privacy policy|terms of use|salary range|hourly rate|interview rounds?)\b)", re.I,
)


def _term_count(text: str, term: str) -> int:
    return len(re.findall(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I))


def detect_role_family(title: str = "", text: str = "") -> dict:
    """Return a transparent role-family classification and signal scores."""
    title = str(title or "").casefold()
    body = str(text or "").casefold()
    scores = Counter()
    for family, signals in _ROLE_SIGNALS.items():
        for term, weight in signals.items():
            scores[family] += min(3, _term_count(body, term)) * weight
            scores[family] += min(2, _term_count(title, term)) * weight * 2
    ordered = sorted(ROLE_FAMILIES[:-1], key=lambda key: (-scores[key], key))
    primary = ordered[0] if ordered and scores[ordered[0]] else "general"
    top = scores[primary] if primary != "general" else 0
    second = scores[ordered[1]] if len(ordered) > 1 else 0
    confidence = 0 if not top else min(100, 45 + top * 3 + max(0, top - second) * 2)
    return {
        "primary": primary,
        "label": ROLE_LABELS[primary],
        "confidence": round(confidence, 1),
        "scores": {key: int(scores[key]) for key in ROLE_FAMILIES[:-1] if scores[key]},
    }


def analyze_job_description(title: str, text: str, requirement_count: int = 0) -> dict:
    """Describe JD quality without filling in missing requirements."""
    raw = str(text or "")
    lines = [line.strip(" \t•*-\u2022") for line in re.split(r"[\r\n•●▪◦‣\uf0b7]+", raw) if line.strip()]
    noise_lines = [line for line in lines if _NOISE.search(line)]
    sections = [name for name, regex in _SECTION_PATTERNS.items() if regex.search(raw)]
    reasons = []
    quality = 100.0
    if len(raw.strip()) < 160:
        quality -= 45
        reasons.append("Job description is very short")
    elif len(raw.strip()) < 350:
        quality -= 20
        reasons.append("Job description has limited detail")
    if requirement_count < 2:
        quality -= 35
        reasons.append("Few assessable requirements were found")
    if lines and len(noise_lines) / len(lines) > .25:
        quality -= 20
        reasons.append("Job description contains substantial page or recruiter noise")
    if not any(section in sections for section in ("required", "preferred", "responsibilities")):
        quality -= 8
        reasons.append("No clear requirement sections were detected")
    role = detect_role_family(title, raw)
    if role["primary"] == "general":
        quality -= 5
        reasons.append("Role family could not be classified confidently")
    return {
        "quality_score": round(max(0.0, quality), 1),
        "quality_label": "High" if quality >= 80 else "Medium" if quality >= 55 else "Low",
        "reasons": reasons,
        "sections": sections,
        "line_count": len(lines),
        "noise_line_count": len(noise_lines),
        "role_family": role,
    }


_HEADING_EXPERIENCE = re.compile(
    r"^(?:(?:professional|work|technical|relevant|industry|career|prior|past|related)\s+)*"
    r"(?:experience|employment history|work history|career history|employment)"
    r"(?:\s*(?:&|and)\s*projects?)?\s*:?$",
    re.I,
)
_HEADING_PROJECTS = re.compile(
    r"^(?:(?:key|selected|academic|technical|relevant)\s+)*projects?\s*:?$",
    re.I,
)
_HEADING_SKILLS = re.compile(
    r"^(?:(?:technical|core|key|primary)\s+)*"
    r"(?:skills|competencies|tools|technologies|tech stack|areas of expertise)"
    r"(?:\s*(?:&|and)\s*(?:skills|tools|technologies|competencies))?\s*:?$",
    re.I,
)
_HEADING_SUMMARY = re.compile(
    r"^(?:(?:professional|executive|career|work)\s+)*"
    r"(?:summary(?: of qualifications)?|profile|objective|about(?: me)?)\s*:?$",
    re.I,
)
_HEADING_EDUCATION = re.compile(
    r"^education(?:\s*(?:&|and)\s*(?:certifications?|training|credentials?))?\s*:?$",
    re.I,
)
_HEADING_CERTIFICATIONS = re.compile(
    r"^(?:certifications?|licenses?(?:\s*(?:&|and)\s*certifications?)?)\s*:?$",
    re.I,
)
_HEADINGS = re.compile(
    r"^(?:(?:(?:professional|work|technical|relevant|industry|career|executive|key|selected|academic|core|primary|prior|past|related)\s+)*"
    r"(?:summary(?: of qualifications)?|profile|objective|about(?: me)?|"
    r"experience|employment history|work history|career history|employment|"
    r"projects?|skills|core competencies|competencies|tools|technologies|tech stack|"
    r"areas of expertise|education|certifications?|licenses?|achievements?|publications?|awards?)"
    r"(?:\s*(?:&|and)\s*(?:tools|skills|technologies|competencies|certifications?|licenses?|training|projects?))?)\s*:?$",
    re.I,
)

RESUME_DATE_RANGE_RE = re.compile(
    r"(?i)(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z.]*\s+\d{4}"
    r"|\b(?:0?[1-9]|1[0-2])/\d{4}|\b(?:19|20)\d{2})\s*"
    r"(?:[-–—]+|\bto\b)\s*"
    r"(?:present|current|now|till\s+date|date|"
    r"(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z.]*\s+\d{4}"
    r"|\b(?:0?[1-9]|1[0-2])/\d{4}|\b(?:19|20)\d{2}))"
)


def normalize_resume_section(raw_line: str) -> str:
    """Classify a candidate resume heading into a canonical section name, or ''."""
    cleaned = str(raw_line or "").strip().strip(":•*- ")
    if not cleaned or len(cleaned) >= 80:
        return ""
    if _HEADING_EXPERIENCE.fullmatch(cleaned):
        return "experience"
    if _HEADING_PROJECTS.fullmatch(cleaned):
        return "projects"
    if _HEADING_SKILLS.fullmatch(cleaned):
        return "skills"
    if _HEADING_SUMMARY.fullmatch(cleaned):
        return "summary"
    if _HEADING_EDUCATION.fullmatch(cleaned):
        return "education"
    if _HEADING_CERTIFICATIONS.fullmatch(cleaned):
        return "certifications"
    if _HEADINGS.fullmatch(cleaned):
        low = cleaned.casefold()
        if "experience" in low or "employment" in low or "career history" in low:
            return "experience"
        if "project" in low:
            return "projects"
        if "skill" in low or "competenc" in low or "stack" in low or "tool" in low:
            return "skills"
        if "education" in low:
            return "education"
        if "certif" in low or "licens" in low:
            return "certifications"
        return "summary"
    return ""


def parse_resume_structure(text: str) -> list[tuple[str, str, float, int]]:
    """Return [(section_label, stripped_line, recency_weight, role_block_idx), ...].

    Positions within an Experience section are ordered newest-first per resume
    convention so recent roles (blocks 0-2) receive full recency weight (1.0)
    and older roles decay modestly without guessing undocumented durations.
    """
    section = ""
    raw_entries = []
    role_idx = 0
    saw_role_header = False
    for raw in str(text or "").splitlines():
        line = raw.strip()
        canon = normalize_resume_section(line)
        if canon:
            section = canon
            role_idx = 0
            saw_role_header = False
            raw_entries.append((section, line, role_idx))
            continue
        if section == "experience" and len(line) < 120 and RESUME_DATE_RANGE_RE.search(line):
            if saw_role_header:
                role_idx += 1
            else:
                # First dated block starts at index 1 only if substantive role bullets preceded it.
                saw_role_header = True
                role_idx = 1 if any(sec == "experience" and len(prev) > 25 for sec, prev, _ in raw_entries[-4:]) else 1
        raw_entries.append((section, line, role_idx))

    structured = []
    for sec, line, idx in raw_entries:
        if sec == "experience":
            recency = 1.0 if idx <= 2 else (0.90 if idx <= 4 else 0.80)
        elif sec == "projects":
            recency = 0.95
        elif sec in {"skills", "summary"}:
            recency = 0.50
        else:
            recency = 0.50
        structured.append((sec, line, recency, idx))
    return structured


def build_resume_index(text: str, path: str = "") -> dict:
    """Build a private, hash-keyed evidence index from extracted document text."""
    raw = str(text or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    sections = []
    current = ""
    section_lines = {}
    role_blocks = set()
    for sec, line, _, role_idx in parse_resume_structure(raw):
        if not line:
            continue
        if sec and normalize_resume_section(line):
            current = sec
            sections.append(current)
        if sec == "experience" and role_idx > 0:
            role_blocks.add(role_idx)
        section_lines.setdefault(current or "unclassified", []).append(line)
    skills = []
    # Import lazily to avoid a module cycle; the bank owns the canonical aliases.
    try:
        from core.ats_resume_bank import PATTERNS
        skills = sorted(skill for skill, matcher in PATTERNS.items() if matcher.search(raw))
    except ImportError:
        pass
    years = [line for line in lines if re.search(r"\b\d+\s*\+?\s*(?:years?|yrs?)\b", line, re.I)]
    education = [line for line in lines if re.search(r"\b(?:bachelor|master|ph\.?d|university|college)\b", line, re.I)]
    certifications = [line for line in lines if re.search(r"\b(?:certified|certification|certificate)\b", line, re.I)]
    readability = analyze_readability(raw, path, sections)
    role = detect_role_family("", raw)
    return {
        "sections": sorted(set(sections)),
        "section_count": len(set(sections)),
        "role_block_count": len(role_blocks),
        "skills": skills,
        "years_evidence": years[:20],
        "education_evidence": education[:20],
        "certification_evidence": certifications[:20],
        "role_family": role,
        "readability": readability,
        "character_count": len(raw),
        "line_count": len(lines),
    }


def analyze_readability(text: str, path: str = "", sections=None) -> dict:
    """Estimate ATS parse quality separately from job alignment."""
    raw = str(text or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    sections = list(sections or [])
    score = 100.0
    reasons = []
    if len(raw.strip()) < 300:
        score -= 20
        reasons.append("Very little extractable text")
    elif len(raw.strip()) < 700:
        score -= 10
        reasons.append("Limited extractable text")
    long_lines = sum(1 for line in lines if len(line) > 220)
    # Short synthetic résumés and DOCX table cells can legitimately contain one
    # long extracted line. Treat this as a layout signal only when enough lines
    # exist to make the ratio meaningful.
    if len(lines) >= 8 and long_lines / len(lines) > .15:
        score -= 18
        reasons.append("Reading order may be flattened or multi-column")
    replacement = raw.count("\ufffd")
    if replacement or (raw and sum(ord(ch) < 32 and ch not in "\n\r\t" for ch in raw) / len(raw) > .002):
        score -= 20
        reasons.append("Text contains extraction or encoding artifacts")
    if not sections:
        score -= 12
        reasons.append("Standard resume headings were not detected")
    if not any("experience" in section or "employment" in section for section in sections):
        score -= 8
        reasons.append("Experience section was not detected")
    suffix = str(path or "").lower().rsplit(".", 1)[-1] if "." in str(path or "") else ""
    if suffix not in {"pdf", "docx", "txt"}:
        score -= 25
        reasons.append("Unsupported or unusual document format")
    score = round(max(0.0, score), 1)
    return {
        "score": score,
        "label": "Excellent" if score >= 90 else "Good" if score >= 75 else "Review" if score >= 55 else "Poor",
        "reasons": reasons,
    }


def confidence_score(jd_quality: float, evidence_coverage: float, readability: float) -> dict:
    value = round(.35 * jd_quality + .45 * evidence_coverage + .20 * readability, 1)
    return {
        "score": value,
        "label": "High" if value >= 80 else "Medium" if value >= 60 else "Low",
    }


def extract_requirements_excerpt(text: str, max_chars: int = 2000) -> str:
    """Return a bounded JD excerpt prioritizing requirements/responsibilities over boilerplate."""
    raw = str(text or "")
    if len(raw) <= max_chars:
        return raw

    lines = [
        line.strip(" \t•*-\u2022")
        for line in re.split(r"[\r\n•●▪◦‣\uf0b7]+", raw)
        if line.strip()
    ]
    boilerplate_prefix = re.compile(
        r"^(?:about\s+us|who\s+we\s+are|company\s+overview|equal\s+opportunity|eeo\b|benefits\s*:)",
        re.I,
    )
    current_section = "intro"
    priority_lines = []
    fallback_lines = []
    for line in lines:
        if _NOISE.search(line):
            continue
        if boilerplate_prefix.match(line):
            current_section = "boilerplate"
            continue
        is_short_heading = len(line) < 90
        if is_short_heading:
            if _SECTION_PATTERNS["required"].search(line):
                current_section = "required"
            elif _SECTION_PATTERNS["preferred"].search(line):
                current_section = "preferred"
            elif _SECTION_PATTERNS["responsibilities"].search(line):
                current_section = "responsibilities"
            elif _SECTION_PATTERNS["benefits"].search(line):
                current_section = "boilerplate"

        if current_section in {"required", "preferred", "responsibilities"}:
            priority_lines.append(line)
        elif current_section != "boilerplate":
            if re.search(r"\b(?:require\w*|qualif\w*|must\b|years?\b|skills?|experience\s+with)\b", line, re.I):
                priority_lines.append(line)
            else:
                fallback_lines.append(line)

    selected = "\n".join(priority_lines).strip()
    if len(selected) < 40:
        combined = priority_lines + fallback_lines
        selected = "\n".join(combined).strip() or raw
    if len(selected) <= max_chars:
        return selected
    return selected[:max_chars].rstrip()


_CLOUD_PLATFORM_TERMS = {
    "aws", "azure", "gcp", "terraform", "kubernetes", "docker", "databricks", "snowflake",
    "bigquery", "redshift", "fabric", "synapse", "data factory", "adf", "glue", "s3",
    "emr", "athena", "adls", "bedrock", "vertex ai", "sagemaker", "azure openai",
    "opensearch", "ansible", "helm", "argocd", "dlt", "unity catalog",
}


def requirement_category(requirement) -> str:
    source = str(getattr(requirement, "source", "") or "")
    text = str(getattr(requirement, "text", "") or "")
    priority = int(getattr(requirement, "priority", 2) or 2)
    if priority == 1:
        return "preferred"
    if re.search(r"\b\d+\s*\+?\s*(?:years?|yrs?)\b|\bsenior|lead|principal\b", source, re.I):
        return "experience"
    if re.search(r"\b(?:degree|bachelor|master|ph\.?d|certif)\w*\b", source, re.I):
        return "education_certification"
    alternatives = tuple(getattr(requirement, "alternatives", ()) or ())
    if text in _CLOUD_PLATFORM_TERMS or any(alt in _CLOUD_PLATFORM_TERMS for alt in alternatives):
        return "cloud_platform"
    if re.search(r"\b(?:banking|finance|healthcare|retail|telecom|insurance|manufacturing)\b", source, re.I):
        return "domain"
    return "required_technical" if priority == 3 else "responsibilities"


CATEGORY_WEIGHTS = {
    "required_technical": 35,
    "experience": 20,
    "responsibilities": 15,
    "cloud_platform": 10,
    "preferred": 10,
    "domain": 5,
    "education_certification": 5,
}


def category_alignment(evidence: list[dict]) -> tuple[float, dict]:
    """Return dynamic category alignment; absent categories receive no weight."""
    grouped = {}
    for item in evidence:
        category = str(item.get("category") or "required_technical")
        grouped.setdefault(category, {"credit": 0.0, "total": 0.0, "items": 0})
        priority = float(item.get("priority") or 1)
        grouped[category]["credit"] += float(item.get("value") or 0) * priority
        grouped[category]["total"] += priority
        grouped[category]["items"] += 1
    active_weight = sum(CATEGORY_WEIGHTS.get(category, 5) for category in grouped)
    total = 0.0
    output = {}
    for category, values in grouped.items():
        score = 100 * values["credit"] / values["total"] if values["total"] else 0
        weight = CATEGORY_WEIGHTS.get(category, 5)
        total += score * weight
        output[category] = {
            "score": round(score, 1),
            "weight": weight,
            "requirements": values["items"],
        }
    return (round(total / active_weight, 2) if active_weight else 0.0), output

