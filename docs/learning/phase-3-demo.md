# Phase 3 demo (about 20 minutes)

Stock, from an empty business to a godown and an Excel import. Use two browser windows
(one normal, one private) so the owner and a staff member each have their own sign-in.
Start from `docker compose up --build`.

## Option A: start from the demo data

1. Put a password of 10 or more characters in `DEV_SEED_PASSWORD` in `.env`, then run
   `docker compose run --rm web python manage.py seed_dev_data`. It prints three mobile
   numbers: Owner (Gujarati), Manager (English) and Staff (Hindi). The business already
   has 14 items, a godown and a few weeks of entries.
2. Sign in as the **Owner** at <http://localhost:8000/sign-in/>. Home shows **Stock in**,
   **Stock out** and "N items are low on stock". Go straight to step 4 of option B.

## Option B: start from a new business

1. **New owner** (as in the Phase 2 demo): the operator creates a business and the owner
   joins from the invite link. Setup now has four steps:
   - Step 2, **Language and units**: untick units the business never uses (say quintal and
     ton). They disappear from the item forms, and can come back from the Units page.
   - Step 3, **Add your items**: type two items with how many are in stock, for example
     "Cement OPC 53 grade", Bag, 10. Point out **Have a list in Excel? Import it instead**.
2. **Add an item** from **Stock → Add an item**: name, Gujarati name, unit, category (make a
   new one from **Categories**), usual purchase price ₹372, reorder level 100, "In stock
   now" 10. The code `ITEM-0003` is made automatically.
3. **Stock in** from the item page: 40 bags at ₹380, note "Bill 1187". The toast says
   "In stock now: 50 bags". Open the item: the average cost is ₹378.40
   (`docs/learning/phase-3-stock.md`, section 5, shows the sum).

## Then, either way

4. **Staff, no prices** (private window, phone size 360 px, Hindi): invite a Staff member from
   **Team** and join with the link, or sign in as the seeded Staff. Home → **Stock out** →
   type "cem" in the picker (Gujarati and Hindi names match too) → 12 bags, reason
   **Used**. There is no ₹ anywhere: no price box, no stock value column.
5. **Too much out**: try 500 bags. The error says how many there are and what to do.
6. **Double tap**: on Stock in, tap **Record stock in** twice quickly. Only one entry is
   added (the second is "This was already saved.").
7. **Correct count** (owner): the page shows 38; type 37. One entry of −1 "Count corrected".
   Open the entry list: every entry has who, when and the balance after.
8. **Undo**: undo the count correction. A new entry cancels it; both stay in the history.
   Nothing in the ledger is ever edited or deleted.
9. **A godown**: **Settings → Locations → Add location** "Godown". Now the stock forms ask
   where, the items list can filter by location, and the item page has **Move stock**.
   Move 15 bags to the godown; the item page shows both places.
10. **Low stock**: the items list filter **Low stock** shows items at or below their reorder
    level, with a "Low" tag (icon and words, not only colour).
11. **Download**: on the items list, filter to a category and click **Excel**. Open it:
    Gujarati and Hindi names look right, numbers add up, and the staff member's download
    (try it) has no price columns.
12. **Import with a bad row**: **Stock → Import from Excel** → download **Template for new
    items** → fill three rows, one with unit "lengths" → upload. The preview says 2 rows
    are ready and row 4's unit isn't one of yours, listing the units. **Add 2 items**, then
    **Download these rows to fix them**: the bad row with a Problem column.
13. **Activity log** (<http://localhost:8000/activity/>, or **More → Activity log** on a phone):
    filter **Stock** for every entry above in plain words; filter **Items, units and
    categories** for "Imported items from items.xlsx" with rows added and skipped.
14. **The ledger agrees**: `docker compose run --rm web python manage.py check_stock` finds
    nothing to fix.

Things to say while demoing: stock changes only through one service, in one transaction
with the rows locked (two people can't both take the last bag); quantities and money are
decimals, never floats; and another business's item ID gives "page not found".
