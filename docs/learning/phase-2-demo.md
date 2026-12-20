# Phase 2 demo (about 15 minutes)

The whole life of a new business, from the operator to a staff member. Use three browser
windows (or one normal and two private windows) so each person has their own sign-in.
Start from `docker compose up --build`.

1. **Operator account.** `docker compose exec web python manage.py createsuperuser --noinput`
   (reads `DJANGO_SUPERUSER_*` from `.env`). Sign in at <http://localhost:8000/sign-in/>
   with that number. The operator area needs two-step sign-in, so you are sent to set it
   up: scan the QR code with an authenticator app, type the code, keep the 10 recovery codes.
2. **Create a business** at <http://localhost:8000/operator/> → **New business**: name, city,
   state, language, owner's name and mobile number. You get the owner's invite link, shown
   once, with **Share on WhatsApp**.
3. **The owner joins** (window 2, phone size in the device toolbar, 360 px): open the link,
   type a name and password, choose ગુજરાતી. They land in **first-login setup**:
   - Step 1: business details. Choose **Yes** for GST to show the GSTIN field; type a GSTIN
     whose first two digits don't match the state and point out the plain error. Then
     choose **No** and continue.
   - Step 2: language for messages and documents.
   - Step 3: invite a staff member (name, mobile, role **Staff**) → a WhatsApp link.
   Every step has **Skip**, and **Do this later** leaves a checklist on Home.
4. **The staff member joins** (window 3, choose हिन्दी). They see only **Home**: no Team, no
   Settings. Type `/team/` in the address bar: the "You can't open this page" page.
5. **Team page** (owner): last active, change the staff member's role, **Turn off** and
   **Turn on** again (history is kept). **Make a sign-in link** for someone without email:
   a one-time link for 72 hours, to send on WhatsApp.
6. **Roles page:** the four default roles are read-only. **New role**: a name and checkboxes
   grouped by area ("Can see purchase prices"). Try to archive a role someone has: refused.
7. **Activity** (owner): every change above, in plain words, with who and when.
8. **Account page:** change name or language, change password, **Log out other devices**
   (window 2's other sessions end), two-step sign-in on and off.
9. **Lockout:** in a private window, type a wrong password five times: "Signing in is paused".
10. **Isolation:** in the operator area, create a second business. As the first owner, paste
    a team member address from the second business: plain "Page not found", nothing leaked.
11. **Proof:** `docker compose run --rm web pytest`: 589 tests including 103 browser tests
    (the journey above, and every Phase 2 page in three languages at 360 and 1280 px), then
    the green CI run on GitHub. Screenshots are in `test-results/screenshots/`.
