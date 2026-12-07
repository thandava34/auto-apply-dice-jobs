"""Local, evidence-based resume bank. Never edits resumes or profile keywords.

Scores are transparent compatibility estimates, not vendor ATS scores.
No network/model calls are made by this module.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
from dataclasses import dataclass

from core.ats_intelligence import (
    ROLE_LABELS, analyze_job_description, build_resume_index,
    category_alignment, confidence_score, normalize_resume_section,
    parse_resume_structure, requirement_category, role_compatibility,
)
from core.resume_selection_feedback import FEEDBACK

VERSION = 'evidence-3'
MODES = ('ats', 'existing', 'combined')
HYBRID_SHORTLIST_SIZE = 3
# Deliberately conservative aliases: a generic graph DB is NOT Neo4j,
# containers are NOT Docker, and a cloud platform is NOT one of its products.
ALIASES = {
    'python': (), 'java': (), 'javascript': (), 'typescript': (), 'sql': (),
    'golang': ('go language',),
    'aws': ('amazon web services',), 'azure': ('microsoft azure',),
    'gcp': ('google cloud', 'google cloud platform'),
    'spark': ('apache spark',), 'pyspark': (), 'databricks': (),
    'snowflake': (), 'snowpark': (), 'snowflake cortex': ('cortex ai',),
    'bigquery': ('big query',), 'redshift': ('amazon redshift', 'aws redshift'),
    'dbt': ('data build tool',), 'dlt': ('delta live tables',),
    'omni': ('omni analytics',), 'spring boot': (), 'spring framework': ('spring mvc',),
    'semantic modeling': ('semantic modelling', 'semantic model', 'semantic models'),
    'airflow': ('apache airflow',), 'dagster': (), 'prefect': (),
    'flink': ('apache flink',), 'trino': (), 'presto': (), 'polars': (), 'duckdb': (),
    'iceberg': ('apache iceberg',), 'hudi': ('apache hudi',),
    't-sql': ('tsql', 'transact-sql'), 'kafka': ('apache kafka',), 'informatica': (),
    'idmc': (), 'ssis': (), 'ssrs': (), 'power bi': ('powerbi',), 'tableau': (),
    'looker': (), 'fabric': ('microsoft fabric',), 'synapse': ('azure synapse',),
    'data factory': ('azure data factory', 'adf'), 'adls': ('azure data lake', 'adls gen2'),
    'glue': ('aws glue',), 'emr': ('aws emr', 'amazon emr'), 'athena': ('aws athena', 'amazon athena'),
    's3': ('amazon s3',), 'delta lake': (), 'unity catalog': (),
    'etl': ('extract transform load',), 'elt': (), 'data modeling': ('data modelling',),
    'data warehouse': ('data warehousing',),
    'data pipeline': ('data pipelines', 'etl pipeline', 'etl pipelines', 'lakehouse pipeline', 'lakehouse pipelines'),
    'postgresql': ('postgres',), 'mysql': (), 'sql server': ('mssql',),
    'oracle': (), 'mongodb': ('mongo db',), 'redis': (), 'neo4j': ('neo 4j',),
    'docker': (), 'kubernetes': ('k8s',), 'terraform': (), 'ansible': (),
    'helm': (), 'argocd': ('argo cd',), 'opentelemetry': ('otel',),
    'linux': (), 'git': (), 'github actions': (), 'jenkins': (), 'ci/cd': ('cicd',),
    'machine learning': (), 'deep learning': (), 'nlp': ('natural language processing',),
    'pytorch': (), 'tensorflow': (), 'scikit-learn': ('sklearn', 'scikit learn'),
    'ray': ('ray.io',), 'vllm': (), 'pydantic': (), 'pytest': (),
    'mlflow': (), 'mlops': ('ml ops',), 'llmops': ('llm ops',),
    'llm': ('large language models', 'large language model',),
    'generative ai': ('genai', 'gen ai'), 'rag': ('retrieval augmented generation', 'retrieval-augmented generation'),
    'fine-tuning': ('fine tuning', 'finetuning', 'peft', 'lora', 'qlora'),
    'agentic ai': ('agentic workflow', 'agentic workflows', 'ai agent', 'ai agents'),
    'langchain': ('lang chain',), 'langgraph': ('lang graph',), 'llamaindex': ('llama index', 'llama-index'),
    'crewai': ('crew ai',), 'autogen': (),
    'hugging face': ('huggingface',), 'openai': (), 'azure openai': (),
    'anthropic': ('claude', 'claude code'),
    'bedrock': ('amazon bedrock', 'aws bedrock'), 'vertex ai': (), 'sagemaker': (),
    'mcp': ('model context protocol',),
    'fastapi': (), 'django': (), 'flask': (), 'react': (), 'angular': (),
    'nextjs': ('next.js',), 'node.js': ('nodejs',),
    'rest api': ('rest apis', 'restful api'), 'graphql': (), 'c++': (), 'c#': (),
    'scala': (), 'r': (), 'bash': (), 'powershell': (), 'hadoop': (),
    'palantir': (), 'foundry': (), 'sap': (), 'salesforce': (), 'servicenow': (),
    'elasticsearch': (), 'opensearch': (), 'pinecone': (), 'weaviate': (),
    'milvus': (), 'qdrant': (), 'faiss': (), 'chromadb': (), 'fastembed': (), 'onnx': (),
    'statistics': (), 'a/b testing': ('ab testing',), 'forecasting': (),
    'product management': (), 'stakeholder management': (), 'customer research': (),
}

def pattern(term):
    terms = (term,) + ALIASES.get(term, ())
    return re.compile(r'(?<![\w])(?:' + '|'.join(re.escape(t).replace(r'\ ', r'[ \t]+') for t in terms) + r')(?![\w])', re.I)

PATTERNS = {s: pattern(s) for s in ALIASES}
_PREVIEW_TERMS = {'omni', 'spring boot', 'spring framework', 'semantic modeling',
                  'dagster', 'prefect', 't-sql'}
NEGATED = re.compile(r'\b(?:no|not|without|never|lack(?:s|ing)?)\b', re.I)
REQUIREMENT_FILLER = set(('required requirements minimum qualifications qualification preferred skills skill technical '
                          'technology technologies experience years year yrs yr with in and or of the a an to for '
                          'must have should knowledge working work hands on professional using use proficiency '
                          'proficient strong solid good demonstrated practical programming language languages '
                          'at least more than plus is are be ability mandatory expertise familiarity').split())

# Unknown products/processes can still be evaluated from exact resume evidence,
# but only when the JD labels a concise phrase as a requirement.  A previous
# catch-all treated every unrecognised sentence in a Required section (including
# responsibilities, links and website chrome) as a mandatory named tool.  That
# made otherwise usable resumes fail closed before Nvoids could create a draft.
_UNKNOWN_REQUIREMENT_CUE = re.compile(
    r'^\s*(?:required|must(?:\s+have)?|mandatory|preferred|nice\s+to\s+have|desirable|'
    r'experience\s+with|knowledge\s+of|proficien(?:cy|t)\s+(?:in|with)|'
    r'familiarity\s+with|hands-on(?:\s+experience)?\s+with)\s*:?\s*',
    re.I,
)
_JD_NOISE_LINE = re.compile(
    r'(?:https?://|www\.|\S+@\S+|^\s*(?:view|apply|pages?|keywords?|share|save|report)\b)',
    re.I,
)
_RESPONSIBILITY_VERBS = {
    'architect', 'build', 'collaborate', 'communicate', 'create', 'define',
    'deliver', 'deploy', 'design', 'develop', 'drive', 'ensure', 'implement',
    'lead', 'maintain', 'manage', 'monitor', 'optimize', 'partner', 'perform',
    'provide', 'review', 'support', 'test', 'troubleshoot', 'work',
}
_UNKNOWN_NOISE_WORDS = {
    'apply', 'benefits', 'company', 'description', 'details', 'image', 'job',
    'keywords', 'location', 'onsite', 'page', 'pages', 'rate', 'remote',
    'role', 'salary', 'share', 'team', 'thanks', 'view',
}


def _concise_unknown_requirement(line, unknown_words, weight):
    """Return a named unknown requirement, or empty for prose/website noise."""
    if weight not in (1, 3) or line.endswith(':') or _JD_NOISE_LINE.search(line):
        return ''
    cue = _UNKNOWN_REQUIREMENT_CUE.match(line)
    if not cue:
        return ''
    words = [word.strip('.-') for word in unknown_words]
    words = [word for word in words if word and word not in _UNKNOWN_NOISE_WORDS]
    if not words or len(words) > 6 or len(line) > 100:
        return ''
    if any(word in _RESPONSIBILITY_VERBS for word in words):
        return ''
    return ' '.join(words)

@dataclass(frozen=True)
class Requirement:
    text: str
    priority: int
    source: str
    kind: str = 'skill'
    alternatives: tuple[str, ...] = ()
    hands_on: bool = False

@dataclass
class Selection:
    rankings: list
    eligible: list
    review_reason: str = ''
    disposition: str = 'needs_review'
    selected_candidate: dict | None = None


def best_readable_candidate(selection, *, allow_insufficient_requirements=False,
                            allow_qualification_review=False, minimum_score=0):
    """Return the top safely readable ranking for an explicitly enabled fallback.

    This is not an eligibility result. Callers must retain the strict assessment
    reason and decide whether their external action is allowed to use it.
    """
    if not selection or not getattr(selection, 'rankings', None):
        return None
    if (not allow_insufficient_requirements
            and 'Insufficient job requirements' in str(getattr(selection, 'review_reason', ''))):
        return None
    fatal_markers = (
        'Duplicate profile identifiers',
        'Profile must-have restriction not met',
        'Resume ATS readability needs review',
    )
    qualification_markers = (
        'Required experience/qualification needs manual review',
        'Required legal/work authorization needs manual review',
        'Required certification needs manual review',
    )
    candidates = selection.rankings
    if any('must_have_blockers' in candidate for candidate in candidates):
        candidates = sorted(candidates, key=lambda candidate: -float(candidate.get('ats_score') or 0))
    for item in candidates:
        reason = str(item.get('review_reason', ''))
        if (item.get('file_hash') and item.get('file_path') and not item.get('must_have_blockers')
                and not item.get('file_readability_blocked')
                and not item.get('job_quality_blocked')
                and float(item.get('ats_score', item.get('score')) or 0) >= float(minimum_score or 0)
                and not any(marker in reason for marker in fatal_markers)
                and (allow_qualification_review or not any(marker in reason for marker in qualification_markers))
                and (allow_insufficient_requirements or 'Insufficient job requirements' not in reason)):
            return item
    return None


def best_auto_viable_candidate(selection, *, minimum_score=35):
    """Return the highest-ranked verified resume for autonomous auto mode.

    Used only when strict must-have perfection was not achieved by any resume,
    while preserving all fail-closed barriers: valid file hash, readable document,
    no duplicate IDs, no unmet profile must_have restrictions, no unresolved
    clearance blockers, non-trivial JD length, and meeting minimum_score.
    """
    if not selection or not getattr(selection, 'rankings', None):
        return None
    fatal_markers = (
        'Duplicate profile identifiers',
        'Profile must-have restriction not met',
        'Resume ATS readability needs review',
        'Insufficient job requirements',
    )
    candidates = sorted(
        selection.rankings,
        key=lambda candidate: (
            -float(candidate.get('hybrid_score', candidate.get('score', 0)) or 0),
            -float(candidate.get('doc_evidence_score', candidate.get('ats_score', 0)) or 0),
            str(candidate.get('id', '')),
        ),
    )
    for item in candidates:
        reason = str(item.get('review_reason', ''))
        if not item.get('file_hash') or not item.get('file_path'):
            continue
        if item.get('file_readability_blocked'):
            continue
        if any(marker in reason for marker in fatal_markers):
            continue
        evidence = item.get('evidence') or []
        if not evidence:
            continue
        if any(
            'clearance' in str(ev.get('source', '')).casefold()
            and ev.get('priority') == 3
            and ev.get('state') != 'Supported'
            for ev in evidence
        ):
            continue
        doc_alignment = float(item.get('ats_score', item.get('score')) or 0)
        if doc_alignment < float(minimum_score or 0):
            continue
        return item
    return None


def best_keyword_fallback_candidate(
    profiles,
    title,
    jd,
    settings=None,
    legacy_matcher=None,
    bank=None,
    job_id=None,
    selection=None,
):
    """Fall back to legacy keyword matching when strict/ATS evidence holds.

    Ranks enabled profiles by configured keywords/title affinity (with
    ``minimum_ats_fit=0`` so long JDs do not drop real keyword matches) and
    pins a readable SHA-256 document hash. Preserves hard safety barriers:
    duplicate profile IDs, missing/unreadable files, unmet profile
    ``must_have`` restrictions, unresolved priority-3 clearance blockers, and
    zero-overlap off-domain jobs remain fail-closed.
    """
    enabled = [p for p in (profiles or []) if p.get('enabled', True) is not False]
    if not enabled:
        return None
    enabled_ids = [p.get('id') for p in enabled]
    if any(enabled_ids.count(pid) > 1 for pid in enabled_ids):
        return None

    cfg = dict(settings or {})
    bank = bank or BANK
    rankings_by_id = {}
    clearance_blocked_ids = set()
    must_have_blocked_ids = set()
    for row in getattr(selection, 'rankings', None) or []:
        rid = str(row.get('id'))
        rankings_by_id[rid] = row
        reason = str(row.get('review_reason', ''))
        if 'Profile must-have restriction not met' in reason:
            must_have_blocked_ids.add(rid)
        if any(
            'clearance' in str(ev.get('source', '')).casefold()
            and ev.get('priority') == 3
            and ev.get('state') != 'Supported'
            for ev in (row.get('evidence') or [])
        ):
            clearance_blocked_ids.add(rid)

    from core.matcher import ResumeMatcher
    if legacy_matcher is None:
        matcher = ResumeMatcher(
            enabled,
            gen_score_cap=float(cfg.get('gen_score_cap', 12.0) or 12.0),
            unique_score_cap=float(cfg.get('unique_score_cap', 30.0) or 30.0),
        )
    elif getattr(legacy_matcher, 'groq_scorer', None) is not None and cfg.get('resume_selection_mode', 'combined') != 'existing':
        matcher = ResumeMatcher(
            enabled,
            semantic_matcher=getattr(legacy_matcher, 'semantic_matcher', None),
            learning_engine=getattr(legacy_matcher, 'learning_engine', None),
            groq_scorer=None,
            gen_score_cap=getattr(legacy_matcher, 'gen_score_cap', float(cfg.get('gen_score_cap', 12.0) or 12.0)),
            unique_score_cap=getattr(legacy_matcher, 'unique_score_cap', float(cfg.get('unique_score_cap', 30.0) or 30.0)),
        )
    else:
        matcher = legacy_matcher

    text_to_score = f"{title}\n{jd}" if title else str(jd or '')
    name_boost_mode = cfg.get('profile_name_boost_mode', 'high')
    try:
        legacy_ranked = matcher.score_profiles(
            text_to_score,
            job_title=title or '',
            job_id=job_id,
            minimum_ats_fit=0.0,
            name_boost_mode=name_boost_mode,
            full_bank=True,
        )
    except TypeError:
        legacy_ranked = matcher.score_profiles(text_to_score, job_title=title or '')

    profile_by_id = {str(p.get('id')): p for p in enabled}
    for row in legacy_ranked or []:
        rid = str(row.get('id'))
        if rid in clearance_blocked_ids or rid in must_have_blocked_ids:
            continue
        profile = profile_by_id.get(rid)
        if profile is None:
            continue
        if any(not pattern(str(must).casefold()).search(jd or '') for must in (profile.get('must_have') or [])):
            continue
        path = row.get('file_path') or profile.get('file_path')
        try:
            resolved, digest, _ = bank.read(path)
        except (OSError, ValueError, TypeError):
            continue
        merged = dict(rankings_by_id.get(rid, {}))
        merged.update(row)
        if rid in rankings_by_id and rankings_by_id[rid].get('ats_score') is not None:
            merged['ats_score'] = rankings_by_id[rid]['ats_score']
        merged.update(
            file_path=resolved,
            file_hash=digest,
            scoring_version=VERSION,
            eligible=True,
            strict_eligible=False,
            keyword_fallback=True,
            review_reason='',
            selection_reason='Legacy keyword fallback selected highest keyword-matched resume',
            selection_warning=(
                'Legacy keyword fallback selected this resume after strict ATS gates did not pass.'
            ),
        )
        return merged

    if isinstance(matcher, ResumeMatcher) and getattr(selection, 'rankings', None):
        fatal_markers = (
            'Duplicate profile identifiers',
            'Profile must-have restriction not met',
            'Resume ATS readability needs review',
        )
        ranked_ats = sorted(
            selection.rankings,
            key=lambda r: (
                -float(r.get('ats_score', r.get('score', 0)) or 0),
                -float(r.get('doc_evidence_score', 0) or 0),
                -float(r.get('semantic_score', 0) or 0),
                -float(r.get('role_compatibility', 0) or 0),
                str(r.get('id', '')),
            ),
        )
        for row in ranked_ats:
            rid = str(row.get('id'))
            reason = str(row.get('review_reason', ''))
            if rid in clearance_blocked_ids or rid in must_have_blocked_ids:
                continue
            if not row.get('file_hash') or not row.get('file_path') or row.get('file_readability_blocked'):
                continue
            if any(marker in reason for marker in fatal_markers):
                continue
            has_signal = (
                float(row.get('ats_score', 0) or 0) > 0
                or bool(row.get('matched_gen'))
                or float(row.get('semantic_score', 0) or 0) >= 25.0
            )
            if not has_signal:
                continue
            candidate = dict(row)
            candidate.update(
                scoring_version=VERSION,
                eligible=True,
                strict_eligible=False,
                keyword_fallback=True,
                review_reason='',
                selection_reason='Document-keyword fallback selected best readable resume',
                selection_warning=(
                    'Keyword fallback selected the highest-matched readable resume after strict ATS gates did not pass.'
                ),
            )
            return candidate

    return None

_SECTIONS = {
    **dict.fromkeys(("requirements", "required", "required skills", "essential skills",
                     "required qualifications", "required skills & qualifications",
                     "required skills and qualifications", "minimum qualifications", "qualifications",
                     "what you'll bring", "what you'll bring to the role", "what you will bring",
                     "what we're looking for", "what we are looking for", "must have", "must-have",
                     "basic qualifications", "core qualifications", "key requirements"), 3),
    **dict.fromkeys(("preferred", "preferred skills", "preferred qualifications", "nice to have",
                     "nice-to-have", "preferred skills & qualifications",
                     "bonus", "bonus points", "bonus points for", "desirable", "good to have"), 1),
    **dict.fromkeys(("responsibilities", "key responsibilities", "core responsibilities",
                     "what you'll do", "what you will do", "duties", "role responsibilities"), 2),
    **dict.fromkeys(("about us", "benefits", "what we offer", "about the company",
                     "equal opportunity", "equal opportunity employer", "eeo",
                     "interview process", "what's in it for you", "compensation",
                     "compensation & benefits", "salary & benefits",
                     "why join capco", "pay transparency"), 0),
}
_EXAMPLES = re.compile(r'\s*\([^)]*(?:e\.g\.|for example|such as)[^)]*\)|[,;:]?\s+(?:e\.g\.|for example|such as)\s+.*', re.I)
_HANDS_ON = re.compile(r'\bhands[- ]on\b|\bexperience (?:with|using|in)\b|'
                       r'\b(?:built|build(?:ing)?|implement(?:ed|ing)?|develop(?:ed|ing)?|'
                       r'deploy(?:ed|ing)?|operat(?:ed|ing))\b', re.I)
_WORK_ACTION = re.compile(r'\b(?:built|developed|designed|implemented|deployed|maintained|operated|used|created|migrated|led|wrote|optimized|managed|integrated|delivered|automated|configured|tested|supported|architected|engineered|orchestrated|streamlined|refactored)\b', re.I)
_ENV_LINE = re.compile(r'^(?:environment|tech\s*stack|technologies|tools(?:\s+used)?|stack)\s*:', re.I)


def requirements(jd, *, revised=False):
    """Extract one common requirement set, independent of candidate profiles."""
    found = {}
    section = 2
    # Browser text often preserves visual bullets without newline characters.
    # Split those markers before parsing so a complete job description is not
    # stored and scored as one giant manual requirement.
    requirement_lines = re.split(r'[\r\n]+|[•●▪◦‣\uf0b7]+', jd)
    for raw in requirement_lines:
        line = raw.strip(' \t•*-')
        if not line:
            continue
        source = line
        examples = ()
        if revised:
            heading, sep, rest = line.partition(':')
            label = heading.strip().casefold().replace('’', "'")
            if label in _SECTIONS:
                section = _SECTIONS[label]
                if not sep or not rest.strip():
                    continue
                line = rest.strip()
            if not section:
                continue
            examples = tuple(match.group() for match in _EXAMPLES.finditer(line))
            line = _EXAMPLES.sub('', line).strip()
            if not line:
                continue
        if re.search(r'\b(?:not required|no experience required|need not)\b', line, re.I):
            continue
        if not revised and len(line) < 85 and re.match(r'^(preferred|nice to have|desirable)', line, re.I):
            section = 1
        elif not revised and len(line) < 85 and re.match(r'^(required|requirements|minimum qualifications|must.have|mandatory)', line, re.I):
            section = 3
        elif not revised and len(line) < 60 and re.match(r'^(?:key\s+)?(?:responsibilities|about us|benefits|what we offer)', line, re.I):
            section = 2
        weight = 1 if re.search(r'\b(preferred|nice.to.have|desirable|a plus)\b', line, re.I) else 3 if re.search(r'\b(required|must|mandatory|minimum)\b', line, re.I) else section
        if revised and weight == 1 and examples:
            optional = tuple(s for s, p in PATTERNS.items() if any(p.search(example) for example in examples))
            if optional:
                label = ' or '.join(optional)
                found.setdefault(label, Requirement(label, 1, source, alternatives=optional))
        skills = [s for s, p in PATTERNS.items() if (revised or s not in _PREVIEW_TERMS) and p.search(line)]
        # Avoid treating overlapping generic aliases as independent requirements.
        if 'azure openai' in skills:
            skills = [s for s in skills if s not in {'azure', 'openai'}]
        scoring_skills = [(skill, ()) for skill in skills]
        if revised and len(skills) >= 2 and re.search(r'\b(?:or|and/or)\b', line, re.I):
            # Group adjacent alternatives, keeping other requirements on the line
            # independent (e.g. Java, Spring Boot or Spring Framework, REST APIs).
            pairs = []
            for clause in re.split(r'[,;]', line):
                if not re.search(r'\b(?:or|and/or)\b', clause, re.I):
                    continue
                local = sorted((s for s in skills if PATTERNS[s].search(clause)),
                               key=lambda s: PATTERNS[s].search(clause).start())
                if len(local) >= 2 and not re.search(r'\band\b(?!/or)', clause, re.I):
                    pairs.append(tuple(local))
                elif len(local) >= 2 and weight == 3:
                    found['ambiguous:' + clause.casefold()] = Requirement(clause, weight, source, 'ambiguous')
            if pairs:
                grouped = {term for group in pairs for term in group}
                scoring_skills = [(s, ()) for s in skills if s not in grouped]
                scoring_skills.extend((' or '.join(group), group) for group in pairs)
        for skill, alternatives in scoring_skills:
            if skill not in found or weight > found[skill].priority:
                found[skill] = Requirement(skill, weight, source, alternatives=alternatives,
                                           hands_on=revised and bool(_HANDS_ON.search(line)))
        residual = line
        for skill in skills:
            residual = PATTERNS[skill].sub(' ', residual)
        unknown_words = [w for w in re.findall(r'[a-z][a-z0-9+#.-]*', residual.casefold())
                         if w not in REQUIREMENT_FILLER]
        # Numeric, legal and credential requirements cannot be satisfied through
        # keyword overlap. Retain them explicitly for evidence review. Unknown
        # named tools are retained only when the source explicitly labels a
        # concise phrase; prose, links and page metadata are never hard gates.
        explicit_fact = re.search(
            r'\d+\s*\+?\s*(?:years?|yrs?)|\b(?:degree|bachelor|master|phd|certified|certification|citizen|clearance|sponsorship|authorization)\b',
            line,
            re.I,
        )
        named_unknown = _concise_unknown_requirement(line, unknown_words, weight)
        if revised and skills:
            named_unknown = ''  # do not turn residual prose into a second requirement
        if revised and re.search(r'\b(?:citizen|sponsorship|work authorization|work permit)\b', line, re.I):
            explicit_fact = named_unknown = False  # handled by the existing applicant-answer flow
        if explicit_fact or named_unknown:
            key = 'context:' + line.casefold()
            found[key] = Requirement(named_unknown or line, weight, source, 'manual')
    return list(found.values())

def explicit_qualification(req, lines):
    """Only compare explicit written claims. Never sum dates or infer facts."""
    years = re.search(r'(\d+)\s*\+?\s*(?:years?|yrs?)', req.source, re.I)
    skills = [s for s, p in PATTERNS.items() if p.search(req.source)]
    if re.search(r'\b(clearance|citizen|authorization|sponsorship|certif)', req.source, re.I):
        return '', 0, 'Unclear'
    degree = re.search(r"\b(bachelor|master|ph\.?d)", req.source, re.I)
    if (degree and degree.group(1).casefold() == 'master'
            and not re.search(r"\bmaster(?:['’]s|s?\s+(?:degree|of|in))\b", req.source, re.I)):
        degree = None  # "master data management" is not a degree requirement
    if years and degree:
        return '', 0, 'Unclear'
    if years:
        if not re.search(r'\bexperience\b', req.source, re.I):
            return '', 0, 'Unclear'
        for _, line in lines:
            stated = re.search(r'(\d+)\s*\+?\s*(?:years?|yrs?)', line, re.I)
            if (stated and int(stated.group(1)) >= int(years.group(1))
                    and all(PATTERNS[s].search(line) for s in skills)
                    and not NEGATED.search(line)):
                return line, 1, 'Supported'
        return '', 0, 'Unclear'
    if degree:
        # Exact degree wording only; higher degrees do not imply an unlisted
        # lower degree, and equivalent experience is never manufactured.
        aliases = {'bachelor': r"bachelor|b\.?s\.?|b\.?a\.?", 'master': r"master|m\.?s\.?|m\.?a\.?", 'phd': r"ph\.?d"}
        key = degree.group(1).lower().replace('.', '')
        field = re.search(r'\b(?:degree|bachelor\S*|master\S*)\s+in\s+([^.;]+)', req.source, re.I)
        education_lines = [line for section, line in lines if 'education' in section]
        field_words = set()
        if field:
            field_words = {
                word.strip('.-') for word in re.findall(r'[a-z][a-z0-9+#.-]{2,}', field.group(1).casefold())
                if word.strip('.-') not in REQUIREMENT_FILLER
                and word.strip('.-') not in {'equivalent', 'related', 'field'}
            }
        for section, line in lines:
            if ('education' in section
                    and re.search(r'(?<!\w)(?:' + aliases[key] + r')(?!\w)', line, re.I)
                    and not NEGATED.search(line)):
                if not field_words:
                    return line, 1, 'Supported'
                line_words = {word.strip('.-') for word in re.findall(r'[a-z][a-z0-9+#.-]{2,}', line.casefold())}
                if field_words.issubset(line_words):
                    return line, 1, 'Supported'
        return ('', 0, 'Missing') if education_lines else ('', 0, 'Unclear')

    # Unknown named tools/processes are still assessable when their meaningful
    # words appear together in one resume line. This is exact local evidence,
    # not semantic inference. An absent phrase is Missing rather than Unclear,
    # so it affects alignment without making every resume a manual-review hold.
    significant = {
        word.strip('.-') for word in re.findall(r'[a-z][a-z0-9+#.-]{2,}', req.text.casefold())
        if word.strip('.-') not in REQUIREMENT_FILLER
    }
    if significant:
        for _, line in lines:
            line_words = {word.strip('.-') for word in re.findall(r'[a-z][a-z0-9+#.-]{2,}', line.casefold())}
            if significant.issubset(line_words) and not NEGATED.search(line):
                return line, 1, 'Supported'
        return '', 0, 'Missing'
    return '', 0, 'Unclear'

def file_hash(path):
    with open(path, 'rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(131072), b''):
            digest.update(block)
        return digest.hexdigest()

def verify_identity(path, expected):
    try:
        return bool(expected) and file_hash(path) == expected
    except OSError:
        return False

class ResumeBank:
    """Hashes every enabled file per comparison; parses unchanged bytes once.

    Cached text is private runtime data, never diagnostic log content.
    """
    def __init__(self, cache_dir=None):
        self.cache_dir = Path(cache_dir) if cache_dir else Path(__file__).resolve().parents[1] / 'data' / 'ats_resume_cache'
        self._memory = {}
        self._structured = {}
        self._lock = threading.RLock()

    def read(self, path):
        from core.file_utils import extract_text_from_file
        path = Path(path).resolve(strict=True)
        if path.suffix.lower() not in {'.pdf', '.docx', '.txt'}:
            raise ValueError('Unsupported document; use PDF, DOCX or TXT')
        if path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError('Document exceeds 10 MB analysis limit')
        digest = file_hash(path)
        key = VERSION + '-' + digest
        with self._lock:
            text = self._memory.get(key)
            if text is None:
                cache = self.cache_dir / (key + '.json')
                try:
                    saved = json.loads(cache.read_text(encoding='utf-8'))
                    text = saved['text'] if (saved['hash'] == digest and saved['version'] == VERSION
                                              and isinstance(saved['text'], str) and len(saved['text'].strip()) >= 80) else None
                except (OSError, ValueError, KeyError, TypeError):
                    text = None
                if text is None:
                    text = extract_text_from_file(str(path))
                    if not verify_identity(path, digest):
                        raise ValueError('Document changed while being read; compare again')
                    if len(text.strip()) < 80:
                        raise ValueError('Insufficient readable text; scan/OCR the document separately')
                    # Caching is optional; a full/unwritable disk never changes scoring.
                    temp = None
                    try:
                        self.cache_dir.mkdir(parents=True, exist_ok=True)
                        fd, temp = tempfile.mkstemp(dir=self.cache_dir, suffix='.tmp')
                        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                            json.dump({'hash': digest, 'version': VERSION, 'text': text}, stream)
                        os.replace(temp, cache)
                    except OSError:
                        pass
                    finally:
                        if temp and os.path.exists(temp):
                            os.unlink(temp)
                if len(self._memory) >= 250:
                    self._memory.clear()
                self._memory[key] = text
        return str(path), digest, text

    def index(self, path):
        """Return hash-pinned text plus a reusable structured evidence index."""
        resolved, digest, text = self.read(path)
        key = VERSION + '-' + digest
        with self._lock:
            structured = self._structured.get(key)
            if structured is None:
                cache = self.cache_dir / (key + '.index.json')
                try:
                    saved = json.loads(cache.read_text(encoding='utf-8'))
                    structured = saved['index'] if (
                        saved.get('hash') == digest and saved.get('version') == VERSION
                        and isinstance(saved.get('index'), dict)
                    ) else None
                except (OSError, ValueError, KeyError, TypeError):
                    structured = None
                if structured is None:
                    structured = build_resume_index(text, resolved)
                    temporary = None
                    try:
                        self.cache_dir.mkdir(parents=True, exist_ok=True)
                        fd, temporary = tempfile.mkstemp(dir=self.cache_dir, suffix='.tmp')
                        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                            json.dump({'hash': digest, 'version': VERSION, 'index': structured}, stream)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(temporary, cache)
                    except OSError:
                        pass
                    finally:
                        if temporary and os.path.exists(temporary):
                            os.unlink(temporary)
                if len(self._structured) >= 250:
                    self._structured.clear()
                self._structured[key] = structured
        return resolved, digest, text, structured

    def assess(self, profiles, title, jd, minimum=60, coverage_minimum=80,
               readability_minimum=55, confidence_minimum=60, margin=3,
               combined=False, legacy_matcher=None, revised=False, auto_mode=False):
        reqs = requirements(jd, revised=revised)
        jd_analysis = analyze_job_description(title, jd, len(reqs))
        job_family = jd_analysis['role_family']['primary']
        rankings = []
        ids = [p.get('id') for p in profiles if p.get('enabled', True) is not False]
        for profile in profiles:
            if profile.get('enabled', True) is False:
                continue
            result = dict(id=profile.get('id'), name=profile.get('name', 'Unnamed'), file_path=profile.get('file_path', ''),
                          score=0.0, ats_score=0.0, idf_score=0.0, recency_score=0.0, doc_evidence_score=0.0,
                          coverage=0.0, eligible=False, review_reason='',
                          evidence=[], file_hash='', scoring_version=VERSION + ('-preview' if revised else ''),
                          ats_readability=0.0, readability_label='Not assessed',
                          selection_confidence=0.0, confidence_label='Low',
                          category_scores={}, role_family='general', role_family_label=ROLE_LABELS['general'],
                          job_role_family=job_family, job_role_family_label=ROLE_LABELS[job_family],
                          role_match=0, role_compatibility=0.25, feedback_score=0, selection_reason='',
                          jd_analysis=jd_analysis, resume_index={},
                          matched_uni=[], matched_gen=[], missing_keywords=[], all_jd_keywords=[r.text for r in reqs],
                          uni_score=0, gen_score=0, learning_boost=0.0, semantic_score=0.0, name_affinity=0.0)
            try:
                path, digest, text, resume_index = self.index(result['file_path'])
                detected_family = resume_index.get('role_family', {}).get('primary', 'general')
                configured_family = str(profile.get('role_family') or '').strip().lower()
                if configured_family not in ROLE_LABELS:
                    configured_family = ''
                effective_family = configured_family or detected_family
                role_match = 100 if configured_family and configured_family == job_family else (
                    80 if detected_family == job_family and job_family != 'general' else 0
                )
                role_compat = role_compatibility(job_family, effective_family)
                readability = resume_index.get('readability', {})
                result.update(
                    file_path=path, file_hash=digest, resume_index=resume_index,
                    ats_readability=float(readability.get('score', 0)),
                    readability_label=readability.get('label', 'Review'),
                    role_family=effective_family,
                    role_family_label=ROLE_LABELS.get(effective_family, ROLE_LABELS['general']),
                    role_match=role_match,
                    role_compatibility=round(role_compat, 3),
                    feedback_score=FEEDBACK.score(job_family, digest),
                    confidence_pct=0.0,
                )
                structured_lines = parse_resume_structure(text)
                lines = [(sec, line) for sec, line, _, _ in structured_lines]
                active_exp_blocks = {
                    (sec, bidx) for sec, line, _, bidx in structured_lines
                    if sec in {'experience', 'projects'} and _WORK_ACTION.search(line)
                }
                credit = assessed = total = 0
                recency_credit = 0.0
                for req in reqs:
                    evidence, value, state = '', 0, 'Missing'
                    best_recency = 0.0
                    total += req.priority
                    if req.kind == 'ambiguous':
                        state = 'Unclear'
                    elif req.kind == 'manual':
                        evidence, value, state = explicit_qualification(req, lines)
                        if value:
                            best_recency = 1.0
                        if (auto_mode and state == 'Unclear'
                                and not re.search(r'\bclearance\b', req.source, re.I)):
                            req_skills = [s for s, p in PATTERNS.items() if p.search(req.source)]
                            has_years = bool(re.search(r'(\d+)\s*\+?\s*(?:years?|yrs?)', req.source, re.I))
                            if has_years and req_skills:
                                skill_ev = {}
                                for skill in req_skills:
                                    pat = PATTERNS[skill]
                                    for sec, line, rw, bidx in structured_lines:
                                        if sec in {'experience', 'projects'} and pat.search(line) and not NEGATED.search(line):
                                            has_action = bool(_WORK_ACTION.search(line)) or (
                                                (sec, bidx) in active_exp_blocks and bool(_ENV_LINE.match(line))
                                            )
                                            if not revised or has_action:
                                                skill_ev[skill] = (line, rw)
                                                break
                                if len(skill_ev) == len(req_skills):
                                    first_line, first_rw = next(iter(skill_ev.values()))
                                    evidence, value, state = first_line, 0.85, 'Supported (Experience)'
                                    best_recency = 0.85 * first_rw
                        if state != 'Unclear':
                            assessed += req.priority
                    else:
                        assessed += req.priority
                        for sec, line, rw, bidx in structured_lines:
                            match = any(PATTERNS[term].search(line)
                                        for term in (req.alternatives or (req.text,)))
                            if match and not NEGATED.search(line):
                                supported = sec in {'experience', 'projects'}
                                if revised:
                                    supported = supported and (
                                        bool(_WORK_ACTION.search(line))
                                        or ((sec, bidx) in active_exp_blocks and bool(_ENV_LINE.match(line)))
                                    )
                                candidate = 1 if supported else .5
                                cand_recency = (1.0 * rw) if supported else 0.5
                                if candidate > value or (candidate == value and cand_recency > best_recency):
                                    evidence, value, best_recency = line, candidate, cand_recency
                        state = 'Supported' if value >= 1 else 'Mentioned only' if value else 'Missing'
                    credit += value * req.priority
                    recency_credit += best_recency * req.priority
                    result['evidence'].append(dict(requirement=req.text, priority=req.priority, source=req.source,
                                                   kind=req.kind, state=state, evidence=evidence,
                                                   value=value, category=requirement_category(req),
                                                   verified=(value >= 1 or (value > 0 and not req.hands_on))))
                    if value:
                        result['matched_gen'].append(req.text)
                    else:
                        result['missing_keywords'].append(req.text)
                flat_score = round(100 * credit / total, 2) if total else 0
                category_score, categories = category_alignment(result['evidence'])
                recency_score = round(100 * recency_credit / total, 2) if total else 0.0
                # Category weighting is the primary score. Retain the flat score
                # for diagnostics and backwards-compatible evidence review.
                result['flat_evidence_score'] = flat_score
                result['category_scores'] = categories
                result['ats_score'] = result['score'] = category_score
                result['recency_score'] = recency_score
                result['idf_score'] = category_score
                result['doc_evidence_score'] = round(0.85 * category_score + 0.15 * recency_score, 2)
                result['coverage'] = round(100 * assessed / total, 2) if total else 0
                confidence = confidence_score(
                    jd_analysis['quality_score'], result['coverage'], result['ats_readability']
                )
                result['selection_confidence'] = confidence['score']
                result['confidence_pct'] = confidence['score']
                result['confidence_label'] = confidence['label']
                reasons = []
                if revised:
                    must_haves = [e for e in result['evidence'] if e['priority'] == 3]
                    if auto_mode:
                        # In auto_mode, resolved 'Supported (Experience)' satisfies unstated
                        # multi-line years when the skill is proven in Experience; explicit
                        # clearance requirements remain strict blockers.
                        blockers = [e['requirement'] for e in must_haves
                                    if not (e['verified'] or (e['state'] == 'Supported (Experience)' and not re.search(r'\bclearance\b', e['source'], re.I)))]
                    else:
                        blockers = [e['requirement'] for e in must_haves if not e['verified']]
                    result.update(must_have_blockers=blockers, must_have_total=len(must_haves),
                                  must_have_verified=len(must_haves) - len(blockers))
                    has_clearance_blocker = any(
                        'clearance' in str(e.get('source', '')).casefold()
                        and not e.get('verified')
                        for e in must_haves
                    )
                    if blockers and (
                        not auto_mode
                        or has_clearance_blocker
                        or result['ats_score'] < max(35.0, float(minimum or 0))
                        or (len(must_haves) > 0 and result['must_have_verified'] == 0)
                    ):
                        reasons.append('Required evidence not verified: ' + ', '.join(blockers))
                    if not text.strip() or float(result['ats_readability']) < readability_minimum:
                        result['file_readability_blocked'] = True
                    if not auto_mode and (len(jd.strip()) < 80 or not reqs or jd_analysis['quality_score'] < 45):
                        result['job_quality_blocked'] = True
                    elif auto_mode and (len(jd.strip()) < 40 or not reqs):
                        result['job_quality_blocked'] = True
                skill_req_count = sum(1 for r in reqs if r.kind == 'skill')
                too_short_jd = (len(jd.strip()) < 40 or not reqs) if (auto_mode and skill_req_count >= 2) else (len(jd.strip()) < 80 or not reqs)
                if too_short_jd:
                    reasons.append('Insufficient job requirements')
                if result['score'] < minimum:
                    reasons.append('Below minimum evidence-based ATS alignment')
                if result['coverage'] < coverage_minimum:
                    reasons.append('Too many requirements need manual assessment')
                if result['ats_readability'] < readability_minimum:
                    reasons.append('Resume ATS readability needs review')
                if result['selection_confidence'] < confidence_minimum:
                    reasons.append('Selection confidence is too low for automatic use')
                if not auto_mode and jd_analysis['quality_score'] < 45:
                    reasons.append('Job description quality is too low for automatic selection')
                elif auto_mode and not reqs and jd_analysis['quality_score'] < 45:
                    reasons.append('Job description quality is too low for automatic selection')
                if any(e['state'] == 'Unclear' and e['priority'] == 3 for e in result['evidence']):
                    if not auto_mode or any('clearance' in str(e.get('source', '')).casefold() and e['state'] == 'Unclear' and e['priority'] == 3 for e in result['evidence']):
                        reasons.append('Required experience/qualification needs manual review')
                if any(e['state'] == 'Missing' and e['priority'] == 3 and e.get('kind') == 'manual'
                       for e in result['evidence']):
                    if not auto_mode or result['ats_score'] < 50:
                        reasons.append('Required named requirement was not found in the resume')
                if ids.count(profile.get('id')) > 1:
                    reasons.append('Duplicate profile identifiers; correct resume bank configuration')
                # Preserve existing profile must-have JD restrictions using the
                # new conservative aliases rather than permissive semantic matches.
                for must in profile.get('must_have', []) or []:
                    if not pattern(str(must).casefold()).search(jd):
                        reasons.append('Profile must-have restriction not met')
                result['review_reason'] = '; '.join(dict.fromkeys(reasons))
                result['eligible'] = not reasons
            except (OSError, ValueError, TypeError) as exc:
                result['review_reason'] = str(exc)
            rankings.append(result)
        readable_rows = [r for r in rankings if r.get('file_hash') and r.get('evidence')]
        if len(readable_rows) >= 2:
            # Cross-bank IDF boosts requirements that distinguish specialist resumes
            # from universally shared skills across the user's resume bank.
            unique_docs = {r['file_hash']: r for r in readable_rows}
            doc_count = len(unique_docs)
            if doc_count >= 2:
                max_idf = math.log(1.0 + doc_count)
                req_df = {}
                for doc_row in unique_docs.values():
                    for ev in doc_row['evidence']:
                        if ev.get('value', 0) > 0:
                            k = ev['requirement']
                            req_df[k] = req_df.get(k, 0) + 1
                for r in readable_rows:
                    w_credit = w_total = 0.0
                    for ev in r['evidence']:
                        df = req_df.get(ev['requirement'], 0)
                        idf_norm = (math.log(1.0 + doc_count / (1.0 + df)) / max_idf) if max_idf > 0 else 1.0
                        w = float(ev.get('priority') or 1) * (0.55 + 0.45 * idf_norm)
                        w_credit += float(ev.get('value') or 0) * w
                        w_total += w
                    idf_score = round(100.0 * w_credit / w_total, 2) if w_total else r['ats_score']
                    r['idf_score'] = idf_score
                    r['doc_evidence_score'] = round(
                        0.60 * r['ats_score'] + 0.25 * idf_score + 0.15 * r['recency_score'],
                        2,
                    )
        rankings.sort(key=lambda r: (-r['score'], -r.get('doc_evidence_score', 0),
                                     -r.get('role_compatibility', 0), -r.get('role_match', 0),
                                     -r.get('feedback_score', 0), -r.get('ats_readability', 0),
                                     str(r['id']), str(r['file_path'])))
        eligible = [r for r in rankings if r['eligible']]
        # Identical bytes under several profile names are one document choice,
        # not an ambiguous pair of different resumes. Still show every profile.
        unique = {}
        for r in eligible:
            unique.setdefault(r['file_hash'], r)
        eligible = list(unique.values())
        reason = ''
        if len(eligible) > 1 and eligible[0]['score'] - eligible[1]['score'] < margin:
            reason = 'Top resumes are too close; review required'
            close = [r for r in eligible if eligible[0]['score'] - r['score'] < margin]
            # Role-family configuration is the primary close-tie decision. A
            # derived family is weaker; explicit user feedback is used only
            # after evidence eligibility and only within this close set.
            tie_ranked = sorted(
                close,
                key=lambda r: (-r.get('role_match', 0), -r.get('feedback_score', 0),
                               -r.get('ats_readability', 0), str(r['id']))
            )
            if len(tie_ranked) == 1 or (
                tie_ranked and (
                    tie_ranked[0].get('role_match', 0), tie_ranked[0].get('feedback_score', 0),
                    tie_ranked[0].get('ats_readability', 0)
                ) > (
                    tie_ranked[1].get('role_match', 0), tie_ranked[1].get('feedback_score', 0),
                    tie_ranked[1].get('ats_readability', 0)
                )
            ):
                winner = tie_ranked[0]
                eligible = [winner] + [r for r in eligible if r is not winner]
                winner['selection_reason'] = 'Close ATS tie resolved by role-family fit, explicit feedback, then readability'
                reason = ''
            if combined and legacy_matcher:
                # Only break a close ATS tie; no candidate is screened out before
                # evidence scoring. Legacy scores cannot override a clear winner.
                close_ids = {r['id'] for r in eligible if eligible[0]['score'] - r['score'] < margin}
                legacy = [r for r in legacy_matcher.score_profiles(jd, job_title=title) if r['id'] in close_ids]
                if legacy and (len(legacy) == 1 or legacy[0]['score'] > legacy[1]['score']):
                    winner = next(r for r in eligible if r['id'] == legacy[0]['id'])
                    eligible = [winner] + [r for r in eligible if r is not winner]
                    winner['selection_reason'] = 'Close ATS tie resolved by configured legacy tie-breaker'
                    reason = ''
            if reason:
                eligible = []
        disposition = 'selected' if eligible else 'needs_review'
        if not eligible and not reason:
            readable = [item for item in rankings if item.get('file_hash')]
            if readable:
                top = readable[0]
                top_reason = top.get('review_reason') or 'Eligibility checks did not pass'
                definite_mismatch = any(marker in top_reason for marker in (
                    'Required named requirement was not found in the resume',
                    'Profile must-have restriction not met',
                ))
                if float(top.get('ats_score', 0.0)) < float(minimum) or definite_mismatch:
                    disposition = 'no_match'
                    reason = (f"No suitable resume. Best candidate '{top.get('name', 'Unnamed')}' "
                              f"scored {top.get('ats_score', 0.0)}/100 with "
                              f"{top.get('coverage', 0.0)}% assessed coverage: {top_reason}")
                else:
                    reason = (
                        f"No eligible resume. Best candidate '{top.get('name', 'Unnamed')}' "
                        f"scored {top.get('ats_score', 0.0)}/100 with "
                        f"{top.get('coverage', 0.0)}% assessed coverage: {top_reason}"
                    )
            else:
                reason = 'No eligible resume; enabled resume files were unavailable or unreadable'
        if eligible and not eligible[0].get('selection_reason'):
            eligible[0]['selection_reason'] = 'Highest eligible evidence-based ATS alignment'
        return Selection(rankings, eligible, reason, disposition)

BANK = ResumeBank()


def _hybrid_selection(profiles, title, jd, settings, legacy_matcher, bank, job_id=None, *, revised=False, auto_mode=False):
    """Legacy shortlist followed by local ATS evidence reranking.

    Legacy preserves the user's flexible profile vocabulary and historical
    learning.  ATS supplies local, explainable document evidence with cross-bank
    IDF and recency weighting.  No network/provider call is introduced here and
    explicit file, must-have, readability and required-evidence blockers stay closed.
    """
    if legacy_matcher is None:
        from core.matcher import ResumeMatcher
        legacy_matcher = ResumeMatcher(
            profiles,
            gen_score_cap=float(settings.get('gen_score_cap', 12.0)),
            unique_score_cap=float(settings.get('unique_score_cap', 30.0)),
        )

    # Combined mode must remain local.  Rebuild only the lightweight matcher
    # wrapper when a production Dice matcher carries a Groq scorer; semantic
    # and historical learning instances may be reused without network calls.
    if getattr(legacy_matcher, 'groq_scorer', None) is not None:
        from core.matcher import ResumeMatcher
        legacy_matcher = ResumeMatcher(
            profiles,
            semantic_matcher=getattr(legacy_matcher, 'semantic_matcher', None),
            learning_engine=getattr(legacy_matcher, 'learning_engine', None),
            groq_scorer=None,
            gen_score_cap=getattr(legacy_matcher, 'gen_score_cap', float(settings.get('gen_score_cap', 12.0))),
            unique_score_cap=getattr(legacy_matcher, 'unique_score_cap', float(settings.get('unique_score_cap', 30.0))),
        )

    legacy_ranked = legacy_matcher.score_profiles(
        jd,
        job_title=title,
        job_id=job_id,
        minimum_ats_fit=0 if (revised or auto_mode) else float(settings.get(
            'minimum_ats_fit', settings.get('resume_minimum_ats_fit', 25)
        )),
        name_boost_mode=settings.get('profile_name_boost_mode', 'off' if auto_mode else 'high'),
        full_bank=True,
    )
    if not legacy_ranked and not (revised or auto_mode):
        return Selection([], [], 'Legacy shortlist found no eligible resume', 'no_match')

    enabled_ids = [str(profile.get('id')) for profile in profiles
                   if profile.get('enabled', True) is not False]
    duplicates = {profile_id for profile_id in enabled_ids if enabled_ids.count(profile_id) > 1}
    if duplicates:
        return Selection(
            [], [],
            'Duplicate profile identifiers; correct resume bank configuration before hybrid selection',
            'needs_review',
        )

    profile_by_id = {str(profile.get('id')): profile for profile in profiles
                     if profile.get('enabled', True) is not False}
    shortlist_rows = []
    shortlist_profiles = []
    seen_ids = set()
    for row in legacy_ranked:
        key = str(row.get('id'))
        profile = profile_by_id.get(key)
        if profile is None or key in seen_ids:
            continue
        seen_ids.add(key)
        shortlist_rows.append(row)
        shortlist_profiles.append(profile)
        if not (revised or auto_mode) and len(shortlist_profiles) >= HYBRID_SHORTLIST_SIZE:
            break
    if not shortlist_profiles and not (revised or auto_mode):
        return Selection([], [], 'Legacy shortlist did not map to a configured resume', 'needs_review')

    default_legacy_w = 20 if auto_mode else 85
    try:
        readability = float(settings.get('ats_readability_minimum', 55))
        legacy_weight = float(settings.get('hybrid_legacy_weight', default_legacy_w))
        if auto_mode and 'ats_engine_version' not in settings and legacy_weight == 85:
            legacy_weight = 20.0
        margin = float(settings.get('ats_bank_margin', 3))
        if not all(math.isfinite(value) and 0 <= value <= 100
                   for value in (readability, legacy_weight, margin)):
            raise ValueError()
    except (TypeError, ValueError):
        return Selection([], [], 'Invalid hybrid selection thresholds', 'needs_review')

    # Alignment, coverage and confidence inform the hybrid score instead of
    # blocking a legacy-shortlisted document.  Hard evidence/configuration and
    # readability checks inside assess() remain authoritative.
    assessed = bank.assess(
        list(profile_by_id.values()) if (revised or auto_mode) else shortlist_profiles,
        title,
        jd,
        minimum=0,
        coverage_minimum=0,
        readability_minimum=readability,
        confidence_minimum=0,
        margin=0,
        **({'revised': True} if (revised or auto_mode) else {}),
        **({'auto_mode': True} if auto_mode else {}),
    )
    legacy_by_id = {str(row.get('id')): (index, row)
                    for index, row in enumerate(shortlist_rows)}

    def base_score(row):
        score = float(row.get('score', 0) or 0)
        if revised or auto_mode:
            score -= float(row.get('learning_boost', 0) or 0)
            # Exclude uncapped 'exact' +9999 spikes from collapsing hybrid normalization.
            boost = float(row.get('name_boost', 0) or 0)
            if boost >= 1000:
                score -= boost
        return max(0.0, score)

    if revised or auto_mode:
        shortlist_rows.sort(key=lambda row: (-base_score(row), str(row.get('id'))))
        legacy_by_id = {str(row.get('id')): (i, row) for i, row in enumerate(shortlist_rows)}
    highest = max(map(base_score, shortlist_rows), default=0)
    has_semantic = auto_mode and any(
        float(row.get('semantic_score', 0) or 0) > 0 for row in shortlist_rows
    )

    for row in assessed.rankings:
        legacy_rank, legacy = legacy_by_id.get(str(row.get('id')), (len(profile_by_id), {}))
        raw_legacy = base_score(legacy)
        # Preserve the actual legacy score gap.  Min/max normalization made a
        # 100-vs-99 close call look like 100-vs-0 and prevented ATS evidence
        # from doing the intended reranking.
        normalized = max(0.0, min(100.0, 100 * raw_legacy / highest)) if highest > 0 else 0.0
        ats_score = float(row.get('ats_score', 0) or 0)
        sem_score = float(legacy.get('semantic_score', 0) or 0)
        if auto_mode:
            doc_base = float(row.get('doc_evidence_score', ats_score) or ats_score)
            compat_nudge = float(row.get('role_compatibility', 0.25) or 0.25) * 4.0
            effective_ats = min(100.0, doc_base + compat_nudge)
            if has_semantic:
                try:
                    sem_w = float(settings.get('ats_semantic_weight', 25.0))
                except (TypeError, ValueError):
                    sem_w = 25.0
                sem_w = max(0.0, min(50.0, sem_w))
                leg_w = min(legacy_weight, max(0.0, 100.0 - sem_w))
                doc_w = max(0.0, 100.0 - sem_w - leg_w)
                hybrid_score = (doc_w * effective_ats + sem_w * sem_score + leg_w * normalized) / 100.0
            else:
                hybrid_score = (legacy_weight * normalized + (100.0 - legacy_weight) * effective_ats) / 100.0
        else:
            hybrid_score = (legacy_weight * normalized + (100 - legacy_weight) * ats_score) / 100
        l_boost = float(legacy.get('learning_boost', 0) or 0)
        matched_uni = sorted(legacy.get('matched_uni', []) or [])
        row.update(
            legacy_rank=legacy_rank + 1,
            legacy_score=round(raw_legacy, 2),
            legacy_normalized_score=round(normalized, 2),
            historical_learning_boost=l_boost,
            learning_boost=l_boost,
            semantic_score=sem_score,
            name_affinity=float(legacy.get('name_affinity', 0) or 0),
            matched_uni=matched_uni,
            uni_score=float(legacy.get('uni_score', 0) or 0),
            gen_score=float(legacy.get('gen_score', 0) or 0),
            hybrid_legacy_weight=legacy_weight,
            hybrid_score=round(hybrid_score, 2),
            score=round(hybrid_score, 2),
        )

    rankings = sorted(
        assessed.rankings,
        key=lambda row: (
            -row.get('hybrid_score', 0),
            -row.get('doc_evidence_score', 0) if (revised or auto_mode) else 0,
            -row.get('role_compatibility', 0) if auto_mode else 0,
            -row.get('role_match', 0) if (revised or auto_mode) else 0,
            row.get('legacy_rank', 999),
            str(row.get('id')),
        ),
    )
    eligible = [row for row in rankings if row.get('eligible')]
    if not eligible:
        reason = assessed.review_reason or 'No resume passed evidence safety checks'
        return Selection(rankings, [], reason, assessed.disposition)

    if revised or auto_mode:
        best_ats = max(row['ats_score'] for row in eligible)
        eligible = [row for row in eligible if best_ats - row['ats_score'] < 10]
        margin = min(margin, 3)
    anchor = eligible[0]
    close = [row for row in eligible
             if anchor['hybrid_score'] - row['hybrid_score'] <= margin
             and (not (revised or auto_mode) or abs(anchor['ats_score'] - row['ats_score']) <= 3)]
    if len(close) > 1:
        # Explicit manual feedback has priority, followed by cross-bank IDF evidence,
        # role compatibility, historical learning, and legacy rank.  Rank is unique,
        # so a close hybrid result remains deterministic instead of halting.
        close.sort(key=lambda row: (
            -row.get('feedback_score', 0),
            -row.get('idf_score', 0) if auto_mode else 0,
            -row.get('role_compatibility', 0) if auto_mode else 0,
            -row.get('historical_learning_boost', 0),
            row.get('legacy_rank', 999),
        ))
        winner = close[0]
        eligible = [winner] + [row for row in eligible if row is not winner]
        winner['selection_reason'] = (
            'Close hybrid score resolved by explicit feedback, historical learning, then legacy rank'
        )
    else:
        eligible[0]['selection_reason'] = (
            'Full bank screened for must-haves, then ranked by document evidence, semantic fit, and profile intent'
            if auto_mode else
            'Full bank screened for must-haves, then ranked by Legacy and local evidence'
            if revised else 'Legacy top-three shortlist reranked by local ATS document evidence'
        )
    return Selection(rankings, eligible, '', 'selected')


def select_resumes(profiles, title, jd, settings, legacy_matcher=None, bank=None, job_id=None,
                   *, revised=None, auto_mode=None):
    # Callers that omit the mode retain the long-standing strict ATS contract;
    # application/UI defaults select the new hybrid explicitly.
    mode = settings.get('resume_selection_mode', 'ats')
    if mode not in MODES:
        return Selection([], [], 'Invalid resume selection mode', 'needs_review')
    effective_auto = bool(settings.get('ats_auto_mode', False) if auto_mode is None else auto_mode)
    effective_revised = bool(
        (settings.get('ats_revised_parser', False) or effective_auto)
        if revised is None else revised
    )
    if mode == 'existing':
        if legacy_matcher is None:
            from core.matcher import ResumeMatcher
            legacy_matcher = ResumeMatcher(
                profiles,
                gen_score_cap=float(settings.get('gen_score_cap', 12.0)),
                unique_score_cap=float(settings.get('unique_score_cap', 30.0)),
            )
        ranked = legacy_matcher.score_profiles(jd, job_title=title,
                    job_id=job_id,
                    minimum_ats_fit=float(settings.get('minimum_ats_fit', settings.get('resume_minimum_ats_fit', 25))),
                    name_boost_mode=settings.get('profile_name_boost_mode', 'high'))
        bank = bank or BANK
        profile_by_id = {profile.get('id'): profile for profile in profiles}
        pinned = []
        invalid = []
        for candidate in ranked:
            item = dict(candidate)
            profile = profile_by_id.get(item.get('id'))
            path = item.get('file_path') or (profile or {}).get('file_path')
            try:
                resolved, digest, _ = bank.read(path)
                item.update(file_path=resolved, file_hash=digest, scoring_version=VERSION,
                            eligible=True, review_reason='')
                pinned.append(item)
            except (OSError, ValueError, TypeError) as exc:
                item.update(eligible=False, review_reason=str(exc), file_hash='')
                invalid.append(item)
        if pinned:
            return Selection(pinned + invalid, pinned, '', 'selected')
        if ranked:
            return Selection(invalid, [], 'Legacy matcher selected only unavailable resume files', 'needs_review')
        return Selection([], [], 'Legacy matcher found no resume above its configured fit threshold', 'no_match')
    if mode == 'combined':
        return _hybrid_selection(
            profiles, title, jd, settings, legacy_matcher, bank or BANK,
            job_id=job_id, revised=effective_revised, auto_mode=effective_auto,
        )
    try:
        minimum, coverage, readability, confidence, margin = [float(settings.get(k, d)) for k, d in
                                     [('ats_bank_minimum', 60), ('ats_bank_coverage', 80),
                                      ('ats_readability_minimum', 55),
                                      ('ats_confidence_minimum', 60), ('ats_bank_margin', 3)]]
        if not all(math.isfinite(v) and 0 <= v <= 100 for v in
                   (minimum, coverage, readability, confidence, margin)):
            raise ValueError()
    except (TypeError, ValueError):
        return Selection([], [], 'Invalid ATS bank thresholds; correct selection settings', 'needs_review')
    return (bank or BANK).assess(profiles, title, jd,
        minimum=minimum,
        coverage_minimum=coverage,
        readability_minimum=readability,
        confidence_minimum=confidence,
        margin=margin,
        combined=False, legacy_matcher=None,
        **({'revised': True} if effective_revised else {}),
        **({'auto_mode': True} if effective_auto else {}))


def apply_auto_mode_defaults(settings):
    """Normalize runtime settings for autonomous document-first auto mode."""
    effective = dict(settings or {})
    mode = effective.get('resume_selection_mode', 'ats')
    if mode == 'combined':
        effective.setdefault('ats_auto_mode', True)
        effective.setdefault('ats_revised_parser', True)
        effective.setdefault('fallback_to_legacy_keywords', True)
        try:
            raw_weight = float(effective.get('hybrid_legacy_weight', 85) or 85)
        except (TypeError, ValueError):
            raw_weight = 85.0
        if 'ats_engine_version' not in effective and raw_weight == 85.0:
            effective['hybrid_legacy_weight'] = 20.0
    elif mode == 'ats' and effective.get('apply_best_available_resume'):
        effective.setdefault('fallback_to_legacy_keywords', True)
    return effective
