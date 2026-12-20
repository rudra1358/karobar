# Phase 1 demo (about 5 minutes)

What to show, in order. Start from a fresh stack so the demo proves the setup works.

1. **Start everything:** `docker compose up --build`. Point out the three services: `db`
   becomes healthy, `migrate` compiles translations and migrates, then exits, and `web` starts.
2. **Sign in as operator staff:** `docker compose exec web python manage.py createsuperuser --noinput`
   (reads `DJANGO_SUPERUSER_*` from `.env`), then sign in at <http://localhost:8000/admin/>.
3. **Open <http://localhost:8000/styleguide/>** on a desktop-width window:
   - colour tokens with their contrast ratios, the five type sizes, Indian number formatting
     (₹1,25,000.00);
   - buttons, form fields with an error summary that links to each field;
   - the stock table: **Compact rows**, then **Refresh** (only the table reloads: htmx);
   - **Cancel order** opens a confirmation dialog; Escape closes it;
   - **Save draft** shows a toast sent by the server.
4. **Switch language** from the header menu to ગુજરાતી, then हिन्दी: the same page, translated.
   Point out the conjunct line (શ્રી ક્ષ જ્ઞ દ્ર) and that translations are drafts.
5. **Phone size:** open the browser's device toolbar at 360 px. The bottom bar appears, nothing
   scrolls sideways, every button is at least 44 px tall.
6. **Error page:** open a missing page with DEBUG off (the browser tests do this; screenshots in
   `test-results/screenshots/404-*.png`).
7. **Proof:** `docker compose run --rm web pytest` (116 tests including 14 browser tests in three
   languages and two sizes), then the green CI run on GitHub.
