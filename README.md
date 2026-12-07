# Career-Ops — Job Automation Suite

**Career-Ops** is a standalone PySide6 desktop application (`career_ops.py` / `career_ops.pyw`) that hosts **Dice Auto-Apply** and **Nvoids Recruiter Outreach** as two independent, concurrent workflows inside one native window with Light and Dark Champagne Gold themes.

- **Dice Auto-Apply** searches Dice, applies contract/keyword filters, ranks and selects the best local résumé profile, handles Easy Apply résumé upload and explicitly configured form answers, and records durable application outcomes.
- **Nvoids Outreach** scrapes or accepts recruiter leads, enforces cooldown/duplicate rules, selects matching résumés, and prepares drafts or sends recruiter emails across configured mail providers.

---

## Prerequisites

Before installing, make sure you have:

1. **Python 3.11+** (Python **3.11** is the tested baseline on Windows, macOS Intel/Apple Silicon, and Linux with a desktop GUI session).
   - **Windows**: Download from [python.org](https://www.python.org/downloads/) and check **"Add Python to PATH"** during installation.
   - **macOS**: Install via [python.org](https://www.python.org/downloads/) or Homebrew (`brew install python@3.11`).
   - **Linux**: Install Python 3.11+, `python3-venv`, and Qt/X11 system libraries required by PySide6.
2. **Google Chrome** (or Brave / Chromium). Selenium Manager automatically resolves a matching ChromeDriver. If your browser is installed in a non-standard location, set `WEB_BROWSER_PATH` in `.env`.
3. **Git** (optional if downloading the repository ZIP).

---

## Installation & Setup

### Option A — Quick Automated Setup (Recommended)

#### 1. Clone the Repository
```bash
git clone https://github.com/thandava34/auto-apply-dice-jobs.git
cd auto-apply-dice-jobs
```

#### 2. Run the Setup Script

**Windows (PowerShell):**
```powershell
python --version
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

**macOS / Linux (Terminal):**
```bash
python3 --version
bash scripts/setup.sh
```

What the setup script does automatically:
1. Creates a local Python virtual environment in `.venv/`.
2. Upgrades `pip` and installs all required dependencies from `requirements.txt` (platform markers automatically install `pywin32` only on Windows and skip it on macOS/Linux).
3. Initializes safe starter config files if they do not exist yet:
   - `.env.example` → `.env`
   - `config/settings.example.json` → `config/settings.json`
   - `config/outreach_settings.example.json` → `config/outreach_settings.json`

#### 3. Verify the Installation Offline
Run the built-in preview self-test (uses synthetic fixture data only — never opens a live browser or mailbox):

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe career_ops.py --preview --self-test
```

**macOS / Linux:**
```bash
.venv/bin/python career_ops.py --preview --self-test
```

You should see:
`OFFLINE UI SELF-TEST PASSED: pages, navigation, independent fixture state, theme/input retention, dialog construction, resize smoke. Not live engine tests.`

---

### Option B — Manual Step-by-Step Setup

If you prefer to run each step manually instead of using `setup.ps1` / `setup.sh`:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
Copy-Item config\settings.example.json config\settings.json
Copy-Item config\outreach_settings.example.json config\outreach_settings.json
```

**macOS / Linux (Terminal):**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
cp config/settings.example.json config/settings.json
cp config/outreach_settings.example.json config/outreach_settings.json
```

---

## Launching Career-Ops

From the repository root:

**Windows (PowerShell):**
```powershell
# Normal launch (starts on Dice workspace)
.\.venv\Scripts\python.exe career_ops.py

# Start directly on Nvoids workspace
.\.venv\Scripts\python.exe career_ops.py --workspace nvoids

# Console-free Windows launch (ideal for a Desktop shortcut)
.\.venv\Scripts\pythonw.exe career_ops.pyw

# Isolated preview mode with synthetic fixture data (no live actions)
.\.venv\Scripts\python.exe career_ops.py --preview
```

**macOS / Linux (Terminal):**
```bash
# Normal launch (starts on Dice workspace)
.venv/bin/python career_ops.py

# Start directly on Nvoids workspace
.venv/bin/python career_ops.py --workspace nvoids

# Isolated preview mode with synthetic fixture data (no live actions)
.venv/bin/python career_ops.py --preview
```

* **Available CLI flags**:
  * `--workspace {dice,nvoids}` — initial workspace tab
  * `--preview` — synthetic fixture data; disables all external browser/mail/account actions
  * `--dark` — launch directly in Dark Champagne Gold theme
  * `--gold-demo` — preview-only running-state visual fixtures (requires `--preview`)
  * `--self-test` — run offline UI self-check and exit (requires `--preview`)
* **Windows console-free errors**: Startup failures from `career_ops.pyw` are recorded in redacted `logs/career_ops_startup.log`.
* **Keyboard shortcut**: Press `Ctrl+K` (`⌘K` on macOS) to focus the command/search bar.

---

## First-Time In-App Configuration

After launching `career_ops.py` for the first time:

1. **Add Résumé Profiles (`Dice -> Résumés`)**:
   - Register your PDF or DOCX résumés (spaces and Unicode filenames are supported), set role families and priority/must-have skills, and use **Audit files -> Re-link selected file** if files move across folders or OS paths.
2. **Save Dice Credentials (`Dice -> Settings -> Account & connection`)**:
   - Enter your Dice email and password and click **Update & save credentials** (plus **Test saved login** to verify).
   - Credentials are stored in **Windows Credential Manager** (Windows) or **macOS Keychain** (macOS) — never written in plaintext to `.env` or JSON files.
3. **Optional AI Keys (`Dice -> AI & Keys` or `Nvoids -> Email Config`)**:
   - Add Groq (`gsk_...`) or Google Gemini (`AIza...`) keys (or set `GROQ_API_KEY` / `GEMINI_API_KEY` in `.env`) for optional résumé keyword scanning, explicit tiebreaks, JD Fit & Gap analysis, and non-sensitive answer disambiguation.
   - Saved API secrets and Gmail OAuth tokens are encrypted using **Windows DPAPI** on Windows or **macOS Keychain** on macOS.
4. **Configure Nvoids Email Provider (`Nvoids -> Email Config`)**:
   - Pick your provider (`outlook_web`, `outlook_api`, `outlook`, `gmail_api`, `gmail_web`, or `zoho_web`), keep **Draft only** enabled while testing, and click **Save configuration**:
     - **Browser providers (`outlook_web`, `gmail_web`, `zoho_web`)**: Use a persistent `chrome_profile/` browser session (sign in during your first session).
     - **Gmail API (`gmail_api`)**: Place your Google Desktop OAuth JSON at `config/gmail_client_secret.json` and click **Connect / Re-authorize**.
     - **Outlook API (`outlook_api`)**: Copy `config/outlook_client.example.json` to `config/outlook_client.json`, fill in your Microsoft Entra Desktop/Public-Client `client_id` (no client secret needed), and click **Connect / Re-authorize**.
     - **Outlook Desktop (`outlook`)**: **Windows only** — uses your local classic Outlook desktop COM session.

---

## Core Features & Simultaneous Execution

- **Independent Concurrent Workers**: Dice (`core/qt_dice_controller.py`) and Nvoids (`core/qt_outreach_batch.py`, `core/qt_outreach_actions.py`) run in separate background threads with independent `instance_lock`s, Chrome sessions (incognito for Dice; persistent `chrome_profile/` for Nvoids web mail), and independent run telemetry. Switching workspaces or Dark/Light themes never interrupts active runs.
- **Live Progress (`PulseDial` & `RunClock`)**: Each workspace displays an independent compact progress dial with actual processed/total counts, active-only monotonic elapsed time, and ETA countdown. **Pause** freezes the clock, **Resume** continues it, **Skip** advances past the current unit cleanly, and **Stop** clears ETA and flushes completed exports safely.
- **Nvoids Records & Bulk Actions**:
  - **Outreach history** cards cover all saved records, regardless of filters; the table footer shows results under the applied filters, page, and selection.
  - **Nvoids job titles**: Undelimited headlines (e.g., `"DevOps Engineer Denver, CO 12 Months"`) keep `"DevOps Engineer"` as the role and `"Denver, CO"` as the location. Explicit JD fields take precedence.
  - **Bulk bookkeeping**: **Mark all called** updates eligible phone records across all matching pages; **Mark all drafted/sent** applies to eligible rows across the full workbook and requires confirmation. Neither action creates drafts or sends emails.
- **Email Config Safeguards**: Switching providers retains inactive providers' saved settings. Setting daily or cycle limits to `0 (no cap)` disables only that cap while other safeguards still apply. Saving `Send` mode does not send mail until you explicitly start and confirm a send action.

---

## Résumé Configuration & ATS Résumé Bank

- **ATS Résumé Bank (`core/ats_resume_bank.py`, `evidence-3`)**: Supports `combined` (document evidence + cross-bank IDF + role recency + shared local FastEmbed ONNX semantic matching), `existing` (keyword/IDF + semantic), and `ats` (strict evidence).
- **Document Identity Pinning & Safe Attachment**:
  - Each run hashes configured files (`SHA-256`) and verifies the file before uploading (`core/resume_attachment.py`).
  - During Dice Easy Apply, `upload_dice_resume` suppresses Chromium's native OS file-picker dialog via CDP `Page.setInterceptFileChooserDialog`, clicks `File options -> Replace` / `Add Resume` / `Upload your resume` when needed, attaches via the scoped HTML `input[type="file"]` (isolated from Cover Letter inputs), verifies the updated card, and holds the temporary snapshot readable until `advance_dice_resume` completes the `Next` step.
  - Persistent pre-submit attachment failures halt Dice in `Needs Review` without blindly skipping subsequent positions.

---

## Mail Providers Support Matrix

| Provider | Platform Support | Notes |
| --- | --- | --- |
| `outlook_web`, `gmail_web`, `zoho_web` | Windows, macOS, Linux | Selenium Chrome providers (`chrome_profile/`); draft-first by default. |
| `outlook_api` | Windows, macOS, Linux | Delegated Microsoft Graph public desktop OAuth (MSAL). DPAPI cache on Windows; session-only elsewhere. |
| `gmail_api` | Windows, macOS, Linux | OAuth2 Desktop client + encrypted token cache (DPAPI on Windows). |
| `outlook` | **Windows only** | Classic Outlook Desktop COM (`win32com`); returns a clear platform error on macOS/Linux. |

---

## Application & Outreach Records

- **SQLite Ledger (`data/bot_state.db`)**: Transactional source of truth for Dice jobs, `application_attempts`, `run_sessions`, `work_items`, `export_tasks`, and Nvoids `outreach_messages`.
- **Excel Workbooks**:
  - Dice: `applied_jobs.xlsx`, `not_applied_jobs.xlsx`, and `excluded_jobs.xlsx` (flushed automatically on completion, `Needs Review` hold, and mid-run `Stop`).
  - Nvoids: `data/outreach_jobs.xlsx` (loaded asynchronously on startup so UI actions remain responsive).
- **Explicit Retries & Review Queue**: Jobs halted pre-submit in `Needs Review` (`Needs Review: ...`) or answered questions (`blocked`) are preserved and can be reviewed via **Review held items…** or explicitly re-queued via **Job Outcomes -> Retry Selected** / **Retry Answered**. Confirmed `applied`, `already_applied`, and `unconfirmed` external submissions are never auto-replayed.

---

## Operational Safety

- Only explicit configured answers auto-fill required questions; AI generation is off by default and blocked for legal, EEO, and eligibility questions.
- Optional **Review visible form before submit** (`review_before_submit`) pauses cleanly for explicit operator confirmation before clicking `Submit`.
- Nvoids enforces **Draft** mode by default, recipient exclusion filters, deduplication/cooldowns, and confirmation checks before marking drafts or sends complete.

---

## Troubleshooting

| Symptom | Resolution |
| --- | --- |
| Missing dependencies or `PySide6` error | Run `.\.venv\Scripts\python.exe -m pip check` (or `.venv/bin/python -m pip check`) and rerun `scripts/setup.ps1` / `scripts/setup.sh`. |
| Browser executable not found | Ensure Google Chrome (or Brave/Chromium) is installed, or set `WEB_BROWSER_PATH` in `.env`. |
| Missing/moved résumé files | Open `Résumés -> Audit files -> Re-link selected file` to update paths without losing profile metadata or history. |
| Excel export delayed/locked | Close open `.xlsx` files in Excel; open `Job Outcomes -> Export` or run another batch to flush pending `export_tasks`. |
| Dice stopped in `Needs Review` | Check `Logs` / `Job Outcomes` or **Review held items…** for the exact pre-submit reason, resolve the résumé or unanswered question, and click `Retry Selected`. |

---

## Known Limitations & Mac Verification Checklist

- **macOS runtime**: Source-level macOS compatibility and Keychain/path handling are implemented; verify on a physical Intel/Apple Silicon Mac by running:
  1. `bash scripts/setup.sh && .venv/bin/python career_ops.py --preview --self-test`
  2. Launch `.venv/bin/python career_ops.py`, save a test credential (confirming the macOS Keychain prompt succeeds), browse & save a PDF/DOCX résumé path with spaces, and confirm Chrome launches (`detect_browser_paths()`).
- **Windows-only features**: `outlook` (classic Outlook COM), Windows DPAPI persistent Gmail/Outlook OAuth caches, and `.pyw` console-free desktop shortcut ergonomics.
- **External sites**: CAPTCHA, MFA prompts, expired job listings, or major third-party DOM changes fail closed to `Needs Review` for manual inspection.

---

## Privacy & Git Hygiene

- Never share or commit `.env`, `config/settings.json`, `config/outreach_settings.json`, OAuth client/token files (`config/*client_secret*.json`, `config/*token*`, `config/outlook_client.json`), `chrome_profile/`, `data/`, `logs/`, or résumé files.
