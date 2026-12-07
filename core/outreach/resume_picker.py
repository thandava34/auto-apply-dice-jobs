from core.matcher import ResumeMatcher

class ResumePicker:
    def __init__(self, profiles, minimum_ats_fit=25.0, semantic_enabled=True,
                 settings=None, learning_engine=None):
        self.profiles = profiles
        self.settings = dict(settings or {})
        self.settings.setdefault('resume_minimum_ats_fit', minimum_ats_fit)
        self.last_selection = None
        self.semantic_enabled = semantic_enabled
        self.minimum_ats_fit = min(100.0, max(0.0, float(minimum_ats_fit)))
        self.learning_engine = learning_engine
        self.semantic_matcher = None
        self._semantic_initialized = False
        # Start with keyword-only matcher — semantic loads lazily on first pick
        self.matcher = ResumeMatcher(
            self.profiles, semantic_matcher=None, learning_engine=self.learning_engine
        )

    def _ensure_semantic(self):
        """Initialize SemanticResumeMatcher on first actual use (not at startup)."""
        if not self.semantic_enabled or self._semantic_initialized or not self.profiles:
            return
        from core.semantic_matcher import SemanticResumeMatcher, get_shared_semantic_matcher
        print("Initializing Semantic Matcher for Outreach (first use)...")
        if getattr(SemanticResumeMatcher, '__module__', '') == 'core.semantic_matcher':
            self.semantic_matcher = get_shared_semantic_matcher(self.profiles)
        else:
            self.semantic_matcher = SemanticResumeMatcher(self.profiles)
        self.matcher = ResumeMatcher(
            self.profiles,
            semantic_matcher=self.semantic_matcher,
            learning_engine=self.learning_engine,
        )
        self._semantic_initialized = True

    def pick_resume(self, job_title, job_description, raw_job=None):
        """
        Takes the JD and title, returns the best matching profile dict.
        """
        if not self.profiles:
            return None
        if raw_job is not None:
            raw_job.pop('ATS Resume Hash', None)
            raw_job.pop('ATS Resume Profile ID', None)

        from core.ats_resume_bank import apply_auto_mode_defaults, select_resumes
        effective_settings = apply_auto_mode_defaults(self.settings)
        mode = effective_settings.get('resume_selection_mode', 'ats')
        if mode in {'existing', 'combined'}:
            self._ensure_semantic()

        text_to_score = f"{job_title}\n{job_description}"
        description = text_to_score if mode == 'existing' else job_description
        self.last_selection = select_resumes(self.profiles, job_title, description,
                                            effective_settings, legacy_matcher=self.matcher)
        results = self.last_selection.eligible
        fallback_used = False
        keyword_fallback_used = False
        auto_mode = bool(effective_settings.get('ats_auto_mode', False))
        send_mode = str(effective_settings.get('send_mode', 'draft')).strip().lower()
        draft_fallback_allowed = bool(effective_settings.get('draft_best_available_resume', auto_mode))
        # Creating a mailbox draft is reversible and still requires the user to
        # review/send it. When enabled (including combined auto-mode drafts), Nvoids
        # may use the highest evidence-ranked readable document even when strict ATS
        # gates do not pass. This never weakens Send mode, the legacy matcher,
        # unreadable files, duplicate IDs or profile must-have conflicts.
        if (not results
                and draft_fallback_allowed
                and send_mode == 'draft'
                and mode in {'ats', 'combined'}):
            from core.ats_resume_bank import best_auto_viable_candidate, best_readable_candidate
            fallback_min = float(effective_settings.get('ats_draft_fallback_minimum', 25) or 25)
            candidate = best_readable_candidate(
                self.last_selection,
                allow_insufficient_requirements=True,
                allow_qualification_review=True,
                minimum_score=fallback_min,
            )
            if candidate is None and auto_mode:
                candidate = best_auto_viable_candidate(
                    self.last_selection,
                    minimum_score=max(30.0, fallback_min),
                )
            if candidate:
                results = [candidate]
                fallback_used = True
        keyword_fallback_allowed = (
            send_mode == 'draft' or bool(self.settings.get('fallback_to_legacy_keywords', False))
        ) and bool(effective_settings.get('fallback_to_legacy_keywords', auto_mode or draft_fallback_allowed))
        if not results and keyword_fallback_allowed:
            from core.ats_resume_bank import best_keyword_fallback_candidate
            candidate = best_keyword_fallback_candidate(
                self.profiles,
                job_title,
                job_description,
                effective_settings,
                legacy_matcher=self.matcher,
                selection=self.last_selection,
            )
            if candidate:
                results = [candidate]
                fallback_used = True
                keyword_fallback_used = True
        if raw_job is not None:
            import json
            disposition = (
                'keyword_fallback' if keyword_fallback_used
                else ('draft_fallback' if fallback_used else self.last_selection.disposition)
            )
            warning = (
                'Legacy keyword fallback selected the best keyword-matched resume; '
                'strict ATS eligibility did not pass. Review the draft and attachment before sending.'
                if keyword_fallback_used else (
                    'Draft-only fallback selected the highest readable ATS-ranked resume; '
                    'strict ATS eligibility did not pass. Review the draft and attachment before sending.'
                    if fallback_used else ''
                )
            )
            raw_job['Resume Assessment'] = {
                'mode': mode,
                'rankings': json.loads(json.dumps(self.last_selection.rankings,
                                      default=lambda v: list(v) if isinstance(v, set) else str(v))),
                'review_reason': self.last_selection.review_reason,
                'disposition': disposition,
                'draft_fallback': fallback_used,
                'keyword_fallback': keyword_fallback_used,
                'selection_warning': warning,
            }

        if not results:
            return None

        # Results are automatically sorted descending by the Matcher engine.
        best_result = results[0]
        best_match_id = best_result['id']
        if raw_job is not None and best_result.get('file_hash'):
            raw_job['ATS Resume Hash'] = best_result['file_hash']
            raw_job['ATS Resume Profile ID'] = best_match_id

        if raw_job is not None:
            raw_job["Matched Skills Info"] = {
                "matched_uni": list(best_result.get("matched_uni", [])),
                "matched_gen": list(best_result.get("matched_gen", [])),
                "score": best_result.get("score", 0.0),
                "confidence": best_result.get("selection_confidence", best_result.get("confidence_pct", 0.0)),
                "semantic_score": best_result.get("semantic_score", 0.0),
                "name_affinity": best_result.get("name_affinity", 0.0),
                "draft_fallback": fallback_used,
            }

        for p in self.profiles:
            if p.get('id') == best_match_id:
                return dict(p, file_path=best_result['file_path'])

        return None

    def extract_recruiter_info(self, job_description):
        """
        Optional: Basic regex or NLP extraction could go here.
        For now, returns empty since Dice doesn't easily expose this in text
        without an LLM.
        """
        import re
        emails = re.findall(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', job_description)
        phones = re.findall(r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', job_description)

        return {
            "emails": emails,
            "phones": phones
        }
