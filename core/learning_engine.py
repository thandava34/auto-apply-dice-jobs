"""
Continual Learning Engine
=========================

This module acts as the persistent memory storage for the bot. It utilizes a 
local SQLite database to track all successful job applications. This historical 
data is then fed back into the `ResumeMatcher` as a 'learning boost', allowing 
the platform to recognize job profiles/characteristics it has historically 
succeeded at and giving them priority.

Upgraded (v2): The learning boost is now similarity-weighted via Jaccard comparison 
of the current job title against past success job titles (max +15 pts, was flat +5).
"""

import re
import sqlite3
import os
import json
from datetime import datetime, timedelta
import functools

class LearningEngine:
    """
    Manages the local `learning_v3.db` SQLite memory.
    
    Database Schema:
    - `successful_apps`:
        - `id` (INTEGER, Primary Key)
        - `profile_id` (INTEGER): Foreign key tying back to settings profiles.
        - `job_title` (TEXT)
        - `job_description` (TEXT): The full text of the job description applied for.
        - `applied_at` (DATETIME)
        - `source` (TEXT): Whether it was applied to via 'auto' bot sweep or 'manual' user training.
    """
    _STOP_WORDS = frozenset({
        'a', 'an', 'the', 'and', 'or', 'in', 'for', 'to', 'with',
        'sr', 'jr', 'senior', 'junior', 'lead', 'principal', 'staff',
        'remote', 'hybrid', 'contract', 'ii', 'iii', 'iv',
    })

    @classmethod
    def _tokenize_title(cls, title: str) -> frozenset:
        tokens = frozenset(re.split(r'[^a-z0-9]+', str(title or '').lower()))
        return tokens - cls._STOP_WORDS - frozenset({''})

    def __init__(self, db_path="data/learning_v3.db", *, read_only=False):
        self.db_path = db_path
        self._conn_args = {"check_same_thread": False}
        if read_only:
            from pathlib import Path
            self._conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro",
                                         uri=True, **self._conn_args)
        else:
            self._ensure_dir()
            self._conn = sqlite3.connect(self.db_path, **self._conn_args)
        self._past_titles_cache: dict = {}
        self._past_title_tokens_cache: dict = {}
        self._boost_cache: dict = {}
        if not read_only:
            self._init_db()

    def _ensure_dir(self):
        directory = os.path.dirname(self.db_path)
        if not os.path.exists(directory):
            os.makedirs(directory)

    def _init_db(self):
        conn = self._conn
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        cursor = conn.cursor()

        # Create table for successful applications
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS successful_apps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER,
                job_title TEXT,
                job_description TEXT,
                applied_at DATETIME,
                source TEXT DEFAULT 'manual'
            )
        ''')
        
        # Add source column to existing databases if needed
        try:
            cursor.execute('ALTER TABLE successful_apps ADD COLUMN source TEXT DEFAULT "manual"')
        except sqlite3.OperationalError:
            pass # Already exists
            
        # Table for "rejected" or manually skipped jobs (optional but good for 'negative' training)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS skipped_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_title TEXT,
                job_description TEXT,
                reason TEXT
            )
        ''')

        # ── Persistent email dedup across sessions ──────────────────────
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS contacted_emails (
                email       TEXT PRIMARY KEY,
                job_title   TEXT,
                contacted_at DATETIME,
                source      TEXT DEFAULT 'nvoids'
            )
        ''')

        # ── Technical Skill Intelligence & Demand Memory ────────────────
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS learned_skills (
                profile_id INTEGER,
                skill_name TEXT,
                frequency INTEGER DEFAULT 1,
                last_seen DATETIME,
                PRIMARY KEY (profile_id, skill_name)
            )
        ''')

        # ── Dead/removed job listing URLs (never re-open these) ─────────
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS dead_listings (
                url     TEXT PRIMARY KEY,
                seen_at DATETIME
            )
        ''')

        # ── Performance indexes ──────────────────────────────────────────
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_profile_id ON successful_apps(profile_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_applied_at ON successful_apps(applied_at)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_learned_skills ON learned_skills(profile_id, frequency)')

        conn.commit()

    def record_success(self, profile_id, job_title, job_description, source='auto'):
        """Records a successful application to the DB and extracts learned tech skills."""
        try:
            cursor = self._conn.cursor()
            cursor.execute('''
                INSERT INTO successful_apps (profile_id, job_title, job_description, applied_at, source)
                VALUES (?, ?, ?, ?, ?)
            ''', (profile_id, job_title, job_description, datetime.now().isoformat(), source))
            self._conn.commit()
            # Invalidate only this profile's cached titles and boosts
            self._invalidate_profile_caches(profile_id)

            # Auto-extract technical skills from description and record in learned_skills memory
            if job_description and profile_id:
                try:
                    from core.matcher import ResumeMatcher
                    matcher = ResumeMatcher([])
                    extracted_skills = matcher.extract_jd_keywords(job_description)
                    for sk in extracted_skills:
                        self.record_learned_skill(profile_id, sk)
                except Exception as _ex:
                    pass

        except Exception as e:
            print(f"FAILED to record success in AI Memory: {e}")

    def record_learned_skill(self, profile_id: int, skill_name: str):
        """Records or updates a learned technical skill for a candidate profile."""
        if not skill_name or not profile_id:
            return
        clean_skill = str(skill_name).strip().title()
        try:
            cursor = self._conn.cursor()
            cursor.execute('''
                INSERT INTO learned_skills (profile_id, skill_name, frequency, last_seen)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(profile_id, skill_name) DO UPDATE SET
                    frequency = frequency + 1,
                    last_seen = excluded.last_seen
            ''', (profile_id, clean_skill, datetime.now().isoformat()))
            self._conn.commit()
        except Exception as e:
            print(f"FAILED to record learned skill: {e}")

    def get_learned_skills(self, profile_id: int | None = None, limit: int = 25) -> list[tuple[str, int]]:
        """Returns top learned technical skills and their frequency count."""
        try:
            cursor = self._conn.cursor()
            if profile_id:
                cursor.execute('''
                    SELECT skill_name, SUM(frequency) as total
                    FROM learned_skills
                    WHERE profile_id = ?
                    GROUP BY skill_name
                    ORDER BY total DESC LIMIT ?
                ''', (profile_id, limit))
            else:
                cursor.execute('''
                    SELECT skill_name, SUM(frequency) as total
                    FROM learned_skills
                    GROUP BY skill_name
                    ORDER BY total DESC LIMIT ?
                ''', (limit,))
            return cursor.fetchall()
        except Exception:
            return []

    def get_past_successes(self, profile_id=None):
        """Retrieves list of past successful jobs for a specific profile (or all)."""
        cursor = self._conn.cursor()
        if profile_id:
            cursor.execute('SELECT job_title, job_description FROM successful_apps WHERE profile_id = ?', (profile_id,))
        else:
            cursor.execute('SELECT job_title, job_description FROM successful_apps')
        return cursor.fetchall()

    def _invalidate_profile_caches(self, profile_id=None):
        """Clear cached past titles, tokens, and boosts for one profile or all."""
        if profile_id is None:
            self._past_titles_cache.clear()
            self._past_title_tokens_cache.clear()
            self._boost_cache.clear()
            return
        self._past_titles_cache.pop(profile_id, None)
        self._past_title_tokens_cache.pop(profile_id, None)
        self._boost_cache = {k: v for k, v in self._boost_cache.items() if k[0] != profile_id}

    def _cached_past_titles(self, profile_id):
        """Instance-level cached fetch of past job titles for a profile."""
        if profile_id not in self._past_titles_cache:
            rows = self.get_past_successes(profile_id)
            self._past_titles_cache[profile_id] = tuple(r[0] for r in rows if r[0])
        return self._past_titles_cache[profile_id]

    def _cached_past_title_tokens(self, profile_id) -> tuple[frozenset, ...]:
        """Return pre-tokenized non-empty past title token sets for a profile."""
        if profile_id not in self._past_title_tokens_cache:
            titles = self._cached_past_titles(profile_id)
            tokens = tuple(t for t in (self._tokenize_title(title) for title in titles) if t)
            self._past_title_tokens_cache[profile_id] = tokens
        return self._past_title_tokens_cache[profile_id]

    def get_similarity_boost(self, profile_id, current_job_title: str,
                             max_boost: float = 15.0) -> float:
        """
        Computes a Jaccard-similarity-weighted learning boost (0.0 – max_boost).

        Instead of a flat +5, this method:
          1. Fetches all past success job titles for this profile (cached & pre-tokenized).
          2. Tokenizes the current job title.
          3. Computes Jaccard similarity against cached past title tokens.
          4. Returns `avg_jaccard * max_boost` (capped), so profiles with many
             closely-related past successes earn a proportionally bigger boost.
        """
        if not current_job_title or not profile_id:
            return 0.0

        max_boost_val = float(max_boost)
        cache_key = (profile_id, current_job_title.lower().strip(), max_boost_val)
        if cache_key in self._boost_cache:
            return self._boost_cache[cache_key]

        past_titles = self._cached_past_titles(profile_id)
        if not past_titles:
            self._boost_cache[cache_key] = 0.0
            return 0.0

        current_tokens = self._tokenize_title(current_job_title)
        if not current_tokens:
            result = round(min(5.0, max_boost_val), 2)
            self._boost_cache[cache_key] = result
            return result

        past_token_sets = self._cached_past_title_tokens(profile_id)
        if not past_token_sets:
            self._boost_cache[cache_key] = 0.0
            return 0.0

        similarities = []
        for past_tokens in past_token_sets:
            intersection = current_tokens & past_tokens
            union        = current_tokens | past_tokens
            jaccard      = len(intersection) / len(union) if union else 0.0
            similarities.append(jaccard)

        avg_jaccard = sum(similarities) / len(similarities)
        boost       = round(min(avg_jaccard * max_boost_val, max_boost_val), 2)
        self._boost_cache[cache_key] = boost
        return boost

    def get_stats(self):
        """
        Returns a dict of profile_id: { 'manual': count, 'auto': count }
        """
        cursor = self._conn.cursor()
        cursor.execute('''
            SELECT profile_id, source, COUNT(*)
            FROM successful_apps
            GROUP BY profile_id, source
        ''')
        rows = cursor.fetchall()

        stats = {}
        for pid, source, count in rows:
            if pid not in stats:
                stats[pid] = {'manual': 0, 'auto': 0}
            s_key = 'auto' if source == 'auto' else 'manual'
            stats[pid][s_key] += count
        return stats

    def close(self):
        """Explicitly close the persistent SQLite connection."""
        try:
            self._conn.close()
        except Exception:
            pass

    def reset_memory(self):
        """Deletes the entire history for a fresh start."""
        try:
            self._conn.close()
        except Exception:
            pass
        removed = False
        if os.path.exists(self.db_path):
            try:
                os.remove(self.db_path)
                for suffix in ("-wal", "-shm"):
                    if os.path.exists(self.db_path + suffix):
                        os.remove(self.db_path + suffix)
                removed = True
            except Exception:
                pass
        self._conn = sqlite3.connect(self.db_path, **self._conn_args)
        if not removed:
            try:
                cursor = self._conn.cursor()
                for tbl in ('successful_apps', 'skipped_jobs', 'contacted_emails', 'dead_listings'):
                    cursor.execute(f'DELETE FROM {tbl}')
                self._conn.commit()
            except Exception as e:
                print(f"Error clearing tables in reset_memory: {e}")
        self._init_db()
        self._invalidate_profile_caches(None)
        print("AI Memory reset.")

    def clear_contacted_emails(self):
        """Wipes all rows from contacted_emails so recruiter outreach history is reset."""
        try:
            cursor = self._conn.cursor()
            cursor.execute('DELETE FROM contacted_emails')
            self._conn.commit()
            print("Contacted emails history cleared.")
        except Exception as e:
            print(f"FAILED to clear contacted emails: {e}")

    def delete_profile_history(self, profile_id):
        """Deletes all training data associated with a specific profile."""
        try:
            cursor = self._conn.cursor()
            cursor.execute('DELETE FROM successful_apps WHERE profile_id = ?', (profile_id,))
            self._conn.commit()
            self._invalidate_profile_caches(profile_id)
            print(f"Deleted training data for profile {profile_id}")
        except Exception as e:
            print(f"FAILED to delete training data for profile {profile_id}: {e}")

    # ── Persistent cross-session email dedup ────────────────────────────

    def is_email_contacted(self, email: str, within_days: float | None = None) -> bool:
        """
        Returns True if this recruiter email was contacted recently.

        within_days=None  → True if EVER contacted (legacy permanent block).
        within_days=N     → True only if contacted in the last N days, so
                            recruiters become re-contactable after the window
                            (vendors repost the same roles every few days).
        """
        if not email:
            return False
        try:
            cursor = self._conn.cursor()
            if within_days is None:
                cursor.execute('SELECT 1 FROM contacted_emails WHERE email = ? LIMIT 1',
                               (email.lower().strip(),))
            else:
                cutoff = (datetime.now() - timedelta(days=within_days)).isoformat()
                cursor.execute(
                    'SELECT 1 FROM contacted_emails WHERE email = ? AND contacted_at > ? LIMIT 1',
                    (email.lower().strip(), cutoff)
                )
            return cursor.fetchone() is not None
        except Exception:
            return False

    def mark_email_contacted(self, email: str, job_title: str = "", source: str = "nvoids"):
        """Records (or refreshes) a recruiter contact so the recency window restarts."""
        if not email:
            return
        try:
            cursor = self._conn.cursor()
            cursor.execute('''
                INSERT INTO contacted_emails (email, job_title, contacted_at, source)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    job_title    = excluded.job_title,
                    contacted_at = excluded.contacted_at,
                    source       = excluded.source
            ''', (email.lower().strip(), job_title, datetime.now().isoformat(), source))
            self._conn.commit()
        except Exception as e:
            print(f"FAILED to mark email as contacted: {e}")

    def is_dead_url(self, url: str) -> bool:
        """True if this listing URL was previously found dead/removed."""
        if not url:
            return False
        try:
            cursor = self._conn.cursor()
            cursor.execute('SELECT 1 FROM dead_listings WHERE url = ? LIMIT 1', (url.strip(),))
            return cursor.fetchone() is not None
        except Exception:
            return False

    def mark_dead_url(self, url: str):
        """Remember a removed listing so no future session wastes a page load on it."""
        if not url:
            return
        try:
            cursor = self._conn.cursor()
            cursor.execute('''
                INSERT OR IGNORE INTO dead_listings (url, seen_at) VALUES (?, ?)
            ''', (url.strip(), datetime.now().isoformat()))
            self._conn.commit()
        except Exception:
            pass

    def get_email_stats(self) -> dict:
        """Returns total count of contacted emails, optionally broken down by source."""
        try:
            cursor = self._conn.cursor()
            cursor.execute('SELECT source, COUNT(*) FROM contacted_emails GROUP BY source')
            rows = cursor.fetchall()
            total = sum(c for _, c in rows)
            return {"total": total, "by_source": {s: c for s, c in rows}}
        except Exception:
            return {"total": 0, "by_source": {}}

if __name__ == "__main__":
    le = LearningEngine()
    le.record_success(1, "Data Engineer", "Spark, Python, AWS")
    print(le.get_past_successes(1))
