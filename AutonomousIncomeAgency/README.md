# Autonomous Income Agency — Owner Console

A working, self-hostable owner-only application for a freelance/AI-agency pipeline. It is **not a mock dashboard**: the app stores jobs/tasks/financial records in SQLite, scans configured RSS/Atom feeds, makes actual AI provider requests using an OpenAI-compatible endpoint, drafts proposals, and runs production prompts. The UI is local/private by default and outputs require owner review.

## What is implemented
- Owner password login and 7-day session token
- SQLite persistence
- RSS/Atom job-feed scanning with duplicate protection
- Opportunity analysis via configured LLM
- Proposal draft generation (no auto-send)
- Production task creation and LLM task execution
- Deliverables saved for human QA/review
- Pipeline status management and dashboard
- Income/expense ledger
- Activity/error log
- Settings for AI endpoint/model, API key, owner password, feed URLs

## Honest limitations / activation requirements
- The AI features require a provider API key and a compatible API endpoint/model.
- The RSS sources are disabled initially. Enable only feeds whose terms permit your intended use.
- The app does not log in to freelance platforms, submit applications, message clients, accept contracts, deploy software, spend money, or change payout accounts. These are deliberately approval-gated and not implemented as unattended actions.
- AI-generated work may be wrong. Review deliverables, proposal claims, estimates, licensing and client requirements before delivery.
- This app tracks payments manually; it has no bank connection and must never be given banking passwords, PINs, OTPs or payout credentials.

## Run locally
Requires Python 3.10+; no pip dependencies.

1. Extract the ZIP.
2. Run `start.sh` on Linux/macOS, or `start.bat` on Windows.
3. Open `http://localhost:8080`.
4. Initial password is `change-this-password`. Change it immediately in Settings. Restart after changing owner password.
5. Set an AI API base URL, model and API key. Compatible providers expose `/chat/completions`.
6. Enable/add RSS feeds, save settings, then click **Scan job feeds**.

## Online deployment
Run behind HTTPS and a reverse proxy. Set a strong owner password before deploying. Do not expose port 8080 directly to the public internet. Use a private VPN/allowlist, TLS, backups and host firewall. Configure `PORT` as needed. Set environment `PORT=...` before running. API keys are stored in local `config.json` (protect file permissions); for production, use environment/secret manager instead.

## Data backup
Back up `data/agency.sqlite3` and `config.json`. Do not share these files; they contain private workflow data and provider credentials.

## Security notes
This is an initial functional build, not a security-certified SaaS. For public production use, add HTTPS reverse proxy, rate limiting, CSRF protections, hardened cookie-based sessions, secret-manager integration, database backup/restore, monitoring, and platform/API-specific compliant integrations. It is intended for one owner and private hosting.
