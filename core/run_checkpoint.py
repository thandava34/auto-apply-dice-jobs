"""Small, provider-independent recovery contract."""
from dataclasses import dataclass
import json


def dice_checkpoint_payload(job, resume_files, driver):
    """Persist ATS evidence only when it belongs to the job being checkpointed."""
    payload = {'record': dict(job), 'resume_files': resume_files}
    assessment = getattr(driver, '_resume_assessment', None)
    if assessment is not None and getattr(driver, '_resume_assessment_job_url', None) == job['Job URL']:
        selected = assessment.eligible[0] if assessment.eligible else getattr(assessment, 'selected_candidate', None)
        payload['resume_assessment'] = {
            'rankings': json.loads(json.dumps(assessment.rankings, default=lambda v: list(v) if isinstance(v, set) else str(v))),
            'review_reason': assessment.review_reason,
            'disposition': getattr(assessment, 'disposition', 'needs_review'),
            'selected_file_hash': selected.get('file_hash') if selected else None,
        }
    return payload


@dataclass(frozen=True)
class RunItemCheckpoint:
    bot: str
    item_key: str
    run_id: str
    phase: str

    @property
    def safely_resumable(self):
        return self.phase in {'pending', 'preparing'}


def recovery_settings(config):
    # Explicit allowlist: never persist OAuth tokens, passwords or API keys.
    keys = ('email_provider', 'send_mode', 'target_resume', 'require_resume_attachment',
            'daily_cap', 'cycle_cap', 'cooldown_hours',
            'excluded_vendor_domains', 'excluded_email_addresses', 'use_ai_email',
            'allow_ai_email_auto_send')
    return {key: config[key] for key in keys if key in config}
