# Progress

_Last updated: 2026-12-20 (end of Phase 0 work session 2)_

## Current phase

**Phase 0: Research, questions, decisions. Done.** Next is **Phase 1**: the Docker Compose stack and the Django skeleton. It starts with `/plan` and Rudra's approval. No application code exists yet (by design).

## Done
- Read the brief.
- Research written to `docs/research/RESEARCH_NOTES.md`, with sources and dates: versions, tenancy, auth, number formatting, search, concurrency, IDs, Render, R2/Sentry/email, GST 2.0, GSTIN checksum, DPDP, SMS/DLT, WCAG 2.2, GOV.UK, UX4G, Zoho/Vyapar, Indic typography, low-end Android.
- `docs/DECISIONS.md`: D-001 to D-022. **All are Accepted except D-015 (hosting budget)**, which isn't needed until the first deploy.
  - Session 2 (2026-12-20): Rudra accepted **D-002 Python 3.14** and every Proposed decision (D-003 to D-014, D-016, D-018, D-021). The brief's Section 5 table, `CLAUDE.md`, `docs/DESIGN.md` and `.claude/launch.json` now say 3.14.
  - D-013 accepted means PDFs print the amount in words in English until native-checked Gujarati/Hindi number words exist (this answers question 16).
  - D-021 (Western digits) is accepted but still to check with pilot users.
- Two design directions in `docs/design/mockups/`. **Rudra chose B “Counter” (2026-12-20).** Tokens and contrast checks are in `docs/DESIGN.md`.
- **Fonts: Anek Latin + Anek Devanagari + Anek Gujarati** (D-022, accepted 2026-12-20; the brief was updated). They live in `docs/design/fonts/`, with ₹ and `tnum` checked. The mockups use Anek throughout.
- **PDF test on Linux (Docker) done.** Hindi, Latin, ₹ and numbers are correct. **Mukta Vaani breaks Gujarati conjuncts in every renderer** (the font file is at fault); Anek Gujarati, Noto Sans Gujarati and Hind Vadodara work. Switched to Anek (D-022).
- `CLAUDE.md` and a draft `docs/i18n-glossary.md`.
- `.claude/launch.json` holds a static server for viewing the mockups.
- WSL2 and Docker work (installed 2026-12-20).

## Not done / blocked
- No local git repository yet. **GitHub repo: <https://github.com/rudra1358/karobar>** (created by Rudra, empty as of 2026-12-20). Phase 1 starts with `git init`, a `.gitignore`, and the first push to that repo.

## Next steps
1. Start Phase 1 with `/plan`; wait for Rudra's approval.
2. Rudra answers the remaining open questions below when they can. None of them block Phase 1.

## Open questions for Rudra
From the batch in the chat message of 2026-12-20. None block Phase 1; most matter before pilots or the first deploy.

**Product and pilots**
1. Product name, and a domain to buy (`.in`?).
2. Pilot businesses: how many, what type (shop, wholesaler, workshop…), and which city.
3. Onboarding: Rudra creates businesses + owner invites from the operator area, or a public “Request access” form that Rudra approves?
4. Are the pilot clients GST-registered? Any on the composition scheme?
5. Do any pilots need more than one location (shop + godown)?
6. Do staff have their own smartphones? Do they have email addresses (or only phone numbers)?
7. Default language per pilot (Gujarati / Hindi / English)?
8. The 3–5 must-have reports for the pilots.
9. Date display: `20/12/2026` or `20 Dec 2026`?

**Money and operations**
10. Hosting budget (D-015): about ₹3,850/month (recommended, with paid staging) or about ₹1,430/month (minimal, free staging that resets every 30 days)?
11. Support WhatsApp number to show in the app (Rudra's or a separate business number)?
12. Who is the legal operator for the privacy policy and grievance contact (Rudra as an individual, or a firm)? Is a lawyer and a CA available for review before launch?
13. Who will review the Gujarati and Hindi translations?

**Design**
14. Any brand colour preference beyond ink blue `#1D4E89`?

Answered: design direction (B, D-020), fonts (Anek, D-022), Python 3.14 (D-002), English-only amount in words (D-013), GitHub repo (rudra1358/karobar).

## Known issues
- Mockup icons are hand-drawn approximations of Lucide; Phase 1 vendors the real subset.
- Gujarati and Hindi strings in the mockups and glossary are unreviewed drafts.
