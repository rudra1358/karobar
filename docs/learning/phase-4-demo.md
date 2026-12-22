# Phase 4 demo (about 25 minutes)

One order, from "we're low on cement" to paid. Use two browser windows (one normal, one
private), so the owner and a staff member each have their own sign-in.

## Before you start

1. Rebuild once: `docker compose up --build`. The image has a new tool, and there are new tables.
2. Demo data: put a password of 10 or more characters in `DEV_SEED_PASSWORD` in `.env`, then run
   `docker compose run --rm web python manage.py seed_dev_data`. It prints three mobile numbers:
   Owner (Gujarati), Manager (English), Staff (Hindi). If you ran it in Phase 3, the old demo
   business stays as it was, without suppliers; use a new business instead, or a fresh database.
3. The demo business isn't GST registered, so its orders have no GST. To show GST, use a business
   with a GSTIN and a registered supplier.

## The demo

1. **Home** (owner): an order is waiting for your approval, two deliveries are due, some items
   are low. Every number opens the list it counts.
2. **Order what is low**: tick two items. The quantities are suggested, and one says how much is
   already on order. **Make draft orders** gives one draft for each supplier.
3. **A draft**: change a quantity and watch the total. The server works it out, so what you see
   is what is saved. Under **Terms and language**, the order is in Gujarati, the business's own
   language; choose another one if you like. **Send to supplier** gives the order its number.
4. **The PDF**: **Open PDF to print**. It is in the order's language, whatever language you use.
5. **Share**: **Make a link for WhatsApp**. Open the link in the private window, where nobody is
   signed in: the PDF opens. **Turn off link** and reload it: "This link doesn't open an order any
   more". On a phone (over HTTPS), **Share PDF** opens the phone's own share menu.
6. **Approval**: **Orders → Waiting for approval**. The limit is ₹50,000 (in **Settings**).
   **Send back with a note**, or **Approve order**.
7. **Staff receive goods** (private window, 360 px, Hindi): Home → **माल लें** → the order that
   came in part. The boxes are filled in with what is due. Type a smaller number and add a photo
   of any bill. There is no ₹ anywhere, and no way to open the photo again: the bill shows prices.
8. **Too much**: try more than what is due. The error says how much is left. In Settings,
   **Allow receiving more than ordered** permits it, with a reason.
9. **The owner sees the receipt**: rates, the worked-out amount, the photo. **Change bill details**
   to type what the bill really says.
10. **Undo receipt**: give a reason. The stock goes back, the order waits again, and the receipt
    stays in the list as "Undone".
11. **Goods without an order**: **Receive goods → Goods without an order**, for something bought
    at the counter.
12. **Pay**: open the order → **Record a payment** → ₹5,000 by UPI. The order says "Partly paid".
    **Payments** shows what you owe each supplier; open one for the account line by line.
13. **Activity log**: filter **Purchase orders**, **Goods received** or **Payments**.
14. **The ledger agrees**: `docker compose run --rm web python manage.py check_stock` finds nothing
    to fix.

Things to say while demoing: the app writes payments down but never moves money; nothing that
happened is deleted, only undone; two people can't both receive the last bags; and photos lose
their location before they are stored.

## What to look at in the review

- The PDF pages in all three languages: `test-results/screenshots/po-pdf-en.png`, `-gu.png`,
  `-hi.png` (made by the tests).
- Decisions D-050 to D-059 in `docs/DECISIONS.md`, all made during the build. The ones that change
  what owners see: the average cost leaves GST out, staff can't reopen a bill photo, anyone who sees
  orders can share them, and a draft is suggested up to twice the reorder level.
