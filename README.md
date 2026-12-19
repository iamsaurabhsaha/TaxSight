# TaxSight

TaxSight is a local-first US tax organizer and estimator for tax year 2025. It combines a private
graphical workspace, an optional conversational CLI, reviewed document extraction, a pinned local
PolicyEngine calculation, and clearly labeled what-if scenarios.

> **Important:** TaxSight provides informational estimates. It does not prepare, sign, transmit,
> or e-file a tax return, and it is not a substitute for a tax professional or filing software.

## Install and run

TaxSight runs entirely on your own computer. You need about 2 GB of free disk space, an internet
connection for the one-time install, and Python 3.11, 3.12 or 3.13. Tested on macOS and Linux.
Windows should work with the PowerShell commands below but is not tested in CI.

### 1. Get the code

```bash
git clone https://github.com/iamsaurabhsaha/TaxSight.git
cd TaxSight
```

No Git? Choose **Code → Download ZIP** on GitHub, unzip it, and open a terminal in that folder.

### 2. Install

Choose **one** of the two options. Both install TaxSight and the local PolicyEngine tax engine into a
private `.venv` folder inside the project. Nothing is installed system-wide.

**Option A — uv (recommended).** It's fast and uses the exact tested versions from `uv.lock`. It also
downloads a suitable Python if you don't have one.

```bash
# Install uv once (macOS/Linux). On macOS you can also use: brew install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

uv sync --frozen --extra policyengine
```

On Windows, install uv with
`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, then run the
same `uv sync` command.

**Option B — pip.** Check your Python first with `python3 --version`. It must be 3.11–3.13.

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[policyengine]"
```

```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[policyengine]"
```

The first install downloads the tax engine and can take a few minutes.

### 3. Launch

```bash
# Option A (uv)
uv run taxsight ui

# Option B (pip), with the .venv activated
taxsight ui
```

TaxSight opens **http://127.0.0.1:8765** in your browser. Keep the terminal window open while you
use it, and press **Ctrl+C** in that window to stop TaxSight. Use `taxsight ui --no-open` to start it
without opening a browser.

On macOS you can instead double-click **`Start-TaxSight.command`** in Finder after installing. If
macOS blocks it the first time, right-click it and choose **Open**. If it isn't executable, run
`chmod +x Start-TaxSight.command` once.

Launch TaxSight from a regular terminal or Finder. Some sandboxed tools, including AI coding
assistants that run commands for you, can block access to TaxSight's data folder, and then returns
won't open.

### 4. Optional: local AI with Ollama

You don't need an AI model for manual entry, savings checks, estimates or PDF reports. A local model
adds answers to typed general tax questions and reads uploaded tax documents. TaxSight only talks to a
model on your own machine unless you explicitly allow external services.

1. Install Ollama from [ollama.com/download](https://ollama.com/download).
2. Download a model:
   ```bash
   ollama pull llama3.1        # default model for questions and text documents
   ollama pull gemma3:12b      # optional: also reads photos and scans of forms (gemma3:4b for 8–16 GB RAM)
   ```
3. To use a model other than `llama3.1`, create a file named `.env` in the TaxSight folder (the folder you
   launch from) containing:
   ```dotenv
   TAX_PREP_MODEL=ollama/gemma3:12b
   ```
4. Restart TaxSight. The sidebar shows **Local · Ollama** with the model name and **Connected**.

If Ollama is installed with at least one model but isn't running, `taxsight ui` starts it and stops it
again when TaxSight exits. Set `TAX_PREP_AUTO_START_OLLAMA=false` to opt out.

Optional OCR for scanned PDFs needs Tesseract (`brew install tesseract` on macOS) and the OCR extra:
`uv sync --frozen --extra policyengine --extra ocr` or `pip install -e ".[ocr,policyengine]"`.

### Updating

```bash
git pull
uv sync --frozen --extra policyengine      # or, with pip: pip install -e ".[policyengine]"
```

Then stop TaxSight (Ctrl+C) and launch it again. Refreshing the browser tab alone keeps running the
old version. TaxSight upgrades its database automatically on the next launch. Copy your data folder
first if you want a backup.

### Where your data lives

Returns are stored in `~/.taxsight/tax_prep.db` (`%USERPROFILE%\.taxsight` on Windows). To back up,
quit TaxSight and copy that folder. To remove all TaxSight data, quit TaxSight and delete the folder.
To try TaxSight without touching your real data, run
`TAX_PREP_DB_PATH="$PWD/.test-data/demo.db" taxsight ui`.

## Choose a starting point

TaxSight asks **What would you like help with?** before opening a return.

- **Prepare a tax return** starts or resumes a guided 2025 estimate.
- **Complete a specific task** opens the appropriate tool after any required return setup.
- **Ask a general tax question** uses local Ollama for typed questions and a built-in guide for
  suggested topics. Neither path loads a return or requires a profile. The guide also works
  when Ollama is offline. Each answer shows whether it came from the guide or a model.

Use **Change topic** in the sidebar or **Topics** on a phone to switch paths.
Switching out of the return closes its chat and discards unsaved conversation drafts.

### Local answers and connection status

The sidebar shows the provider, model and connection status above the privacy controls.
The local check refreshes every 30 seconds while the tab is visible. “Connected” means
Ollama responded and reported a compatible installed model. A model can still fail at generation
time. Use the refresh icon to recheck. Remote providers show their configuration and require
confirmation before a fixed connection test. General chat never sends questions to a cloud model.

When you run `taxsight ui`, TaxSight reuses Ollama on the default loopback port or tries to
start it locally if installed with models present. The managed process disables Ollama cloud
access and stops with TaxSight. Set `TAX_PREP_AUTO_START_OLLAMA=false` to opt out.
No models are downloaded. General chat prefers the configured model and otherwise uses the
smallest compatible installed model if the default is missing. Set `TAX_PREP_MODEL=ollama/gemma3:12b`
to pin that installed model across Ollama features. An explicitly specified missing model will
show as missing. Document extraction and the CLI retain their own configured defaults.

The current message and up to three prior exchanges provide context. TaxSight does not add
general questions to the return database. Clearing the chat, refreshing or opening a return
clears the conversation. Stop cancels the browser request. Processing may briefly continue
locally. Model answers are informational and unverified. The resource links are selected by
the app and do not imply the model browsed the linked pages.

To restart, save edits, press Control+C in the TaxSight terminal and launch it again. Refresh
the tab after restart. A browser refresh alone cannot update the running Python service.

## Tax chat

Open a return to start the guided interview. The top panel shows your current topic, progress,
and separate federal and state balances after calculation. Expand **Pending** to see missing
information and jump to a savings question. Use the left sidebar or phone navigation to open
documents, edit your profile, or compare scenarios.

- Type a reply and press Enter, or select a suggested answer. Try “What’s pending?”, “Show my profile”,
  “Student loan interest” or “Help”. This is a rules-based interview for the current return.
  It runs without an AI service and cannot answer arbitrary tax questions.
- Filing status, age and state save as you answer. For a first W-2, enter the amounts one box at a time
  and choose **Save W-2** after reviewing the totals. Use **Profile** for dependents, additional
  income and corrections. The paperclip opens **Documents** for upload and review.
- **Create estimate** keeps you in the conversation. Choose **View estimate** for the full
  calculation, limitations and PDF.
- The transcript stays in memory while you visit other tools for this return. Refreshing,
  switching returns or clearing the chat drops the messages and drafts. Saved return details
  and follow-ups remain. Revisions to the return invalidate unsaved comparisons.
  Leave Social Security numbers and bank details out of messages.

## Find tax savings

After you save a complete profile or finish reviewing uploaded forms, TaxSight asks about possible
deductions and credits. Open **Find tax savings** from the overview to resume or change an answer.
The terminal interview offers the same review before calculation. No AI service is needed for this step.

- The questions adapt to your filing status, age, dependents, income, state and recorded amounts.
  For example, entering mortgage interest brings the property tax and escrow check forward.
- **Preview tax impact** compares your current return with a temporary copy. Review the calculation
  mode and assumptions, then confirm a verified annual amount to save it. A deduction can have zero impact.
- **Review later** keeps an item on the local checklist. A question about a credit never grants it.
  TaxSight links each question to the relevant 2025 IRS publication or instructions. Opening a source
  takes you to the IRS website.
- Financial changes hide the old estimate and prevent downloading its PDF. Recalculate to refresh
  the federal and state balances. Each jurisdiction is settled separately.

Try the synthetic demo. Type **Student loan interest**, choose **Yes**, then send **1000** to
preview the change. Select **Back** to leave the profile untouched, or verify and save the amount.
See [the screening rules and limitations](docs/SAVINGS.md).

## What is new in 0.2

- A responsive local web interface with no account, telemetry, remote fonts, or analytics
- One-command launch with `taxsight ui`
- Local PolicyEngine calculation pinned to a reproducible version
- Explicit supported, estimate-only, limited-fallback, and unavailable states
- Document accept/correct/reject review before any extracted value changes a profile
- Transient browser uploads; original file bytes are discarded after extraction
- Duplicate-document detection and tax-year checks
- Complete W-2 and non-W-2 withholding reconciliation
- Calculation provenance: app, policy, schema, input hash, engine, and warnings
- Typed, non-persistent what-if scenarios
- Real database migrations, Python and frontend lockfiles, and automated release checks

## The local workflow

1. Create a return or explore the synthetic demo.
2. Enter household and income details, or process tax documents.
3. Accept, correct, or reject every extracted document record.
4. Check for missing deductions and credits, then review any scope warnings.
5. Create a local estimate and inspect the full calculation path.
6. Explore temporary what-if scenarios without changing the saved profile.

The graphical interface includes a return dashboard, document inbox, editable profile, calculation
breakdown, what-if lab, local JSON export, and confirmed deletion.

## Privacy model

The safe defaults are deliberately strict:

- The UI binds only to loopback (`127.0.0.1` by default).
- Return data is stored in `~/.taxsight/tax_prep.db`.
- Raw OCR text and full source paths are not stored by default.
- Browser-uploaded file bytes are removed after extraction.
- Extracted fields remain staged until explicit review.
- Cloud LLMs, remote Ollama endpoints, and the PolicyEngine API are refused without explicit consent.
- API keys are passed per request instead of being copied into process-global environment variables.

The SQLite database is not application-level encrypted. Use device full-disk encryption and do not
enter SSNs, tax IDs, addresses, or other unnecessary identifiers. Read the complete
[privacy model](docs/PRIVACY.md) and [security policy](SECURITY.md) before using real return data.

## Calculation modes

### Local PolicyEngine — recommended

Install the optional local engine:

```bash
pip install -e ".[policyengine]"
```

This keeps calculation inputs on the device. The release pins the exact `policyengine-us` version,
and every saved result records its provenance.

### Limited fallback

If PolicyEngine is missing or disabled, TaxSight may produce a visibly labeled limited estimate for
a small supported subset. The fallback is not filing-ready, supports only selected states, and omits
several credits, eligibility rules, and 2025 Schedule 1-A deductions. It fails closed when it cannot
produce a responsible estimate.

### External PolicyEngine API

External calculation is opt-in and sends the tax inputs needed for calculation to PolicyEngine.
Enable it only after reviewing the privacy model:

```dotenv
TAX_PREP_PE_MODE=api
TAX_PREP_ALLOW_EXTERNAL_SERVICES=true
```

## Local document extraction

For document extraction without sending document content to a cloud provider, run Ollama locally and
keep the default provider:

```dotenv
TAX_PREP_LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
```

Optional OCR support requires Tesseract on the operating system and the Python OCR extra:

```bash
pip install -e ".[ocr,policyengine]"
```

Supported extraction schemas currently include W-2, 1099-NEC, 1099-INT, 1099-DIV, 1099-B, 1099-R,
1098-E, and consolidated 1099 records. Every result is staged for review even when confidence is high.

## Supported scope

Version 0.2 supports **tax year 2025 only**. The strongest path is a US resident return with a known
age, filing status, state, W-2 income, ordinary interest/dividends, payments, and common deductions.

Married returns, dependents, self-employment, rental income, retirement basis, miscellaneous income,
unconfirmed capital-gain holding periods, combined SALT inputs, and other complex facts are labeled
estimate-only. Foreign/nonresident returns, multi-state allocation, K-1s, estates and trusts,
cryptocurrency lot imports, and direct e-filing are outside the current scope.

See [the supported-scope matrix](docs/SUPPORTED_SCOPE.md) for the authoritative list.

## CLI

The existing terminal workflow remains available:

```bash
# Local interface
taxsight ui
taxsight ui --no-open

# Returns
taxsight session create --name "2025 taxes" --year 2025
taxsight session list
taxsight interview --name "2025 taxes"

# Reviewed documents
taxsight docs upload w2.png --session "2025 taxes"
taxsight docs list --session "2025 taxes"
taxsight docs review --session "2025 taxes"
taxsight docs check --session "2025 taxes"

# Estimates and reports
taxsight calculate --name "2025 taxes"
taxsight what-if --name "2025 taxes" --scenario "ira_contribution=7000"
taxsight report --name "2025 taxes" --output reports/taxsight.pdf

# Configuration
taxsight config show
taxsight config test
```

## Configuration

Copy `.env.example` to `.env`. The most important settings are:

| Setting | Default | Purpose |
|---|---:|---|
| `TAX_PREP_LLM_PROVIDER` | `ollama` | Document/interview model provider |
| `TAX_PREP_MODEL` | `ollama/llama3.1` | Model to use, e.g. `ollama/gemma3:12b` |
| `TAX_PREP_AUTO_START_OLLAMA` | `true` | Start a local Ollama with `taxsight ui` if needed |
| `TAX_PREP_PE_MODE` | `local` | `local`, `api`, or `disabled` calculation |
| `TAX_PREP_ALLOW_EXTERNAL_SERVICES` | `false` | Required consent gate for all remote services |
| `TAX_PREP_DB_PATH` | `~/.taxsight/tax_prep.db` | Local SQLite database |
| `TAX_PREP_UI_HOST` | `127.0.0.1` | Loopback-only interface binding |
| `TAX_PREP_UI_PORT` | `8765` | Local interface port |
| `TAX_PREP_STORE_RAW_OCR_TEXT` | `false` | Sensitive raw OCR retention |
| `TAX_PREP_STORE_DOCUMENT_PATHS` | `false` | Full source-path retention |

Cloud provider keys are needed only when that provider is explicitly selected.

## Troubleshooting

| What you see | What to do |
|---|---|
| **TaxSight couldn't open your returns** (Local data unavailable) | TaxSight is running but can't use `~/.taxsight`. Quit every TaxSight window and launch it again from a regular terminal or `Start-TaxSight.command`, not from a sandboxed tool. Check that the folder belongs to your account: `ls -ld ~/.taxsight`. |
| **The private TaxSight service isn't responding** | The TaxSight terminal was closed or stopped. Launch it again, then choose **Try again**. |
| `Port 8765 is already in use, so TaxSight did not start.` | Another copy, often an older one, is still running. Press Ctrl+C in its terminal. On macOS, `lsof -nP -iTCP:8765 -sTCP:LISTEN` shows its process ID; stop it with `kill <PID>`. Or use another port: `TAX_PREP_UI_PORT=8766 taxsight ui`. |
| New features or fixes don't appear after `git pull` | Stop TaxSight with Ctrl+C, launch it again, then refresh the tab. |
| Sidebar shows **Offline** or **Model missing** next to Ollama | Install Ollama, run `ollama pull llama3.1`, then select the refresh icon. General questions fall back to the built-in guide meanwhile. |
| **Local PolicyEngine unavailable · limited fallback available** | The tax engine isn't installed in this environment. Re-run the install step with `--extra policyengine` or `".[policyengine]"`. |
| `Start-TaxSight.command` says *Install TaxSight in .venv first* | Run step 2 in this folder first. |
| `requires-python` or version errors during install | Use Python 3.11–3.13, or use Option A (uv), which downloads a suitable Python for you. |

When something else goes wrong, the terminal running TaxSight prints the details.

## Development

The repository uses `uv.lock` and `frontend/package-lock.json` for reproducible development.

```bash
# Python
uv sync --frozen --extra dev --extra policyengine
uv run --no-sync ruff format --check src tests
uv run --no-sync ruff check src tests
uv run --no-sync pytest --cov=ai_tax_prep

# Frontend
cd frontend
npm ci
npm test
npm run build
```

The production frontend is written to `src/ai_tax_prep/web/static` before the wheel is built. CI tests
Python 3.11–3.13, the frontend, database upgrades, the wheel, and the installed CLI.

## Architecture

```text
frontend/                  React + TypeScript local interface
src/ai_tax_prep/
  web/                     Loopback-only FastAPI adapter and packaged assets
  core/                    Profile, sessions, interview state machine
  documents/               OCR, extraction, duplicate detection, review workflow
  tax/                     Capability checks, PolicyEngine adapter, limited fallback
  db/                      SQLite models, repositories, Alembic migrations
  export/                  Unicode-safe PDF report generation
  llm/                     Local/cloud client, prompts, and guardrails
  cli/                     Terminal interface
```

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).

If TaxSight is offered as a network service, the AGPL source-availability requirements apply. A
hosted edition would also require a separate authentication, tenant-isolation, encryption, retention,
rate-limiting, monitoring, and security-review architecture.
