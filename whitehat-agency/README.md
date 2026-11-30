# WhiteHat Agency MVP

A small browser-based workflow prototype for permission-first website security report requests and manual USDT TRC20 payment confirmation.

## Run
Open `index.html` in a modern browser. No build step required.

## Included
- Client order form with website URL, contact, authorization declaration.
- $15 report order flow and wallet display.
- TXID/reference submission and manual admin confirmation.
- Admin dashboard queue and revenue counters.
- Report checklist template export to text.
- Wallet address setting (browser-local only).

## Important limitations
This is **not production-ready**: it stores records in browser localStorage, has no authentication, server/database, email delivery, payment verification, AI model integration, or live scanning. The report generator only creates a checklist template; it does not access the submitted website. Use it as a front-end MVP to develop from. Before public launch, add authenticated backend/admin roles, database, secure payment validation, consent/scope records, mail provider, job queue, logging, and reviewed passive scanning limited to explicitly authorized domains.

## Source agent library
The original Agency Agents project is supplied separately as the reference/source library. This MVP does not embed or execute agent prompts.
