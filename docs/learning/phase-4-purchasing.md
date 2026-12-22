# Phase 4: Suppliers and purchasing — what we built and how it works

Phase 4 connects the stock book to the people you buy from. An order goes out, goods come
in, a bill has to be paid. Each of those is its own document, and each one leaves a trace
that nobody edits afterwards. Read this with the code open; each section names the file.

## 1. What exists now

- **Suppliers** (`apps/suppliers/`): contacts, GST registration, what was owed at the start,
  import from Excel.
- **Purchase orders** (`purchasing/orders.py`, `views.py`, `editor.py`): drafts, approval,
  sending, revisions, cancel, close short.
- **The PDF** (`pdf.py`, `templates/purchasing/po_pdf.html`) in English, Gujarati or Hindi.
- **Sharing** (`sharing.py`): the phone's share menu, or a link that works for 30 days.
- **Receiving** (`receiving.py`): goods into stock, the supplier's bill and its photo, undo.
- **Payments** (`payments.py`): what was paid, what is owed, a supplier's account.
- **Reordering** (`reorder.py`): one draft order for each supplier from what is low.
- **Private uploads** (`apps/core/uploads.py`), which Phase 5's task photos will use too.

## 2. The data model

```mermaid
erDiagram
    Supplier ||--o{ PurchaseOrder : "gets"
    PurchaseOrder ||--o{ PurchaseOrderLine : has
    PurchaseOrder ||--o{ PurchaseOrderRevision : "what was sent before"
    PurchaseOrder ||--o{ ShareLink : "opens the PDF"
    PurchaseOrder |o--o{ GoodsReceipt : "comes in parts"
    Supplier ||--o{ GoodsReceipt : "delivers"
    GoodsReceipt ||--o{ GoodsReceiptLine : has
    GoodsReceipt ||..o{ StockMovement : "reference_id"
    Supplier ||--o{ SupplierPayment : "is paid"
    PurchaseOrder |o--o{ SupplierPayment : "may be for"
```

Three ideas repeat in every table:

- **Nothing that happened is edited.** A wrong receipt or payment gets `undone_at` and a
  reason, and stops counting. A changed order keeps its old version as a revision.
- **Totals that can be added up aren't stored.** What you owe a supplier is worked out from
  the rows each time. (Two totals *are* stored: `StockLevel.quantity`, checked by
  `check_stock`, and `PurchaseOrderLine.received`, which changes only together with a
  receipt, in one transaction.)
- **A sent order keeps a copy of itself** (`snapshot`, a `JSONField`). Rename the supplier
  tomorrow, and yesterday's PDF still shows what they were sent.

## 3. Django and web ideas, in the order you meet them

- **A state machine without a library** (`orders.py`): one function for each step
  (`submit_for_approval`, `approve`, `mark_sent`...). Each locks the order, checks that it is
  still in the right state, changes it and writes the Activity log. A view never sets
  `order.status` itself.
- **Pure functions for money** (`apps/gst/tax.py`): no database and no request, so a test is
  one line long. The live totals on the form and the saved totals call the same function,
  which is why they can't disagree.
- **HTML to PDF** (`pdf.py`): Django renders a template to a string and WeasyPrint lays it
  out on A4. `translation.override(order.language)` renders it in the supplier's language,
  whatever language you use.
- **Signing** (`sharing.py`, `django.core.signing`): `Signer().sign("abc")` gives
  `"abc.<code>"`, and only someone with `SECRET_KEY` can make that code. The link needs no
  secret in the database.
- **Web Share API** (`static/js/share-file.js`): the browser hands a file to the phone's own
  share menu. It exists on phones, so the button stays hidden where it doesn't.
- **File uploads you can trust** (`uploads.py`): a file's name and type come from the browser
  and can be made up. We look at the bytes, and re-save photos with Pillow, which drops
  everything that isn't pixels (such as where the photo was taken).
- **A context manager for cleaning up** (`uploads.stored`): `with stored(...) as name:` keeps
  the file while the receipt is saved, and removes it if saving fails. A database transaction
  can't roll back a file, so we do it ourselves.
- **`Subquery` for two sums at once** (`payments.with_due`): joining receipts and payments in
  one query would count each bill once for every payment. Two subqueries don't.
- **`transaction.on_commit`** (`receiving.change_bill`): the old photo is deleted only after
  the change is really saved.
- **`update_fields`** (`items.update_item`): `save()` writes *every* column as it was when you
  loaded the row. We found that editing an item could put back an old average cost; now only
  the changed columns are written.

## 4. Trace: a staff member receives 25 of 40 bags

`POST /receive/0193f.../` with `l-<line>-quantity=25`, a photo, and the hidden `form_key`.

```mermaid
sequenceDiagram
    participant B as Browser
    participant V as receive_order view
    participant F as ReceiveForm
    participant U as uploads
    participant R as receiving.receive_order
    participant S as stock.goods_in
    participant DB as PostgreSQL
    B->>V: POST (multipart form with the photo)
    V->>V: @permission_required("purchasing.receive")
    V->>DB: the order, for this business (else 404)
    V->>F: is_valid()
    F->>U: clean(photo): open, turn, shrink, save again
    V->>R: order, 25 bags, bill details, photo, key
    R->>U: keep the photo in private storage
    R->>DB: BEGIN
    R->>DB: INSERT form key (a second tap fails here)
    R->>DB: SELECT order FOR UPDATE
    R->>R: 25 is not more than the 40 due
    R->>DB: next GRN number, INSERT receipt
    R->>S: 25 bags at 365, reference = the receipt
    S->>DB: lock item, lock level, INSERT movement, UPDATE level and average cost
    R->>DB: INSERT receipt lines, UPDATE received = 25, status = partly received
    R->>DB: INSERT activity, COMMIT
    V->>B: 302 to the receipt
```

If anything between BEGIN and COMMIT fails, there is no receipt, no stock, no used-up number,
and the photo is removed.

## 5. The sums

**GST on a line** (D-050): 40 bags at ₹365, less 0%, at 18% in the same state.

    taxable = 40 × 365 = 14,600.00
    CGST = SGST = 14,600 × 9% = 1,314.00        total = 17,228.00

Each line is rounded to 2 decimals, then the lines are added, then the order is rounded to
the rupee if Settings says so.

**The cost of stock** (D-057) is the rate after discount and *before* GST: ₹365 a bag. A
registered business normally gets the GST back, so it isn't a cost.

**Two deliveries, two bills.** 25 bags are billed at 10,767.50 → ₹10,768; the other 15 bags
and 10 pipes at 14,012.50 → ₹14,013. Together ₹24,781, while the order said ₹24,780. That
rupee is real: each bill is rounded by itself. What you owe follows the bills.

**What is owed** (D-058):

    due = owed at the start + bills of goods received − payments

## 6. Who waits for whom

Two people receive the last 5 bags at the same moment. Both transactions want the order's row.
The first locks it; the second *waits*. When the first commits, the second reads the order as
it is now, sees that nothing is due, and is refused with "All of this item has already come."

Everyone locks in the same order: **order → receipt → number → items → stock levels**. If one
piece of code locked an item first and then an order, and another did the opposite, each could
hold what the other needs: a deadlock.

Two traps we met here:

- `select_for_update()` with `select_related()` locks the *joined* rows too: the business and
  the supplier. `select_for_update(of=("self",))` locks only the order.
- Saving a row with a foreign key takes a light lock on the row it points to. So the receipt's
  lines are saved *after* the stock service has locked the items.

The tests in `test_receiving.py` under "Two people at once" run real parallel transactions.

## 7. Who may see a price

Staff receive goods but never see a rate, an amount, or the photo of a bill. It isn't enough to
hide it on the page. The form for staff has no amount box, so an amount sent anyway is
ignored; the photo's page checks the permission itself; and the tests look for "₹" on every
page staff can open.

## 8. Common errors and what they mean

| You see | Why | Fix |
|---|---|---|
| `LineProblem: (0, 'quantity', ...)` in a test | A service refused one line; pages turn it into a message next to the box | `pytest.raises(orders.LineProblem)`, or fix the line |
| `IntegrityError: order_numbered_once_placed` | An order left Draft without a number | Use the functions in `orders.py`, never `order.status = ...` |
| `ProtectedError` on a supplier or order | Something points to it (`on_delete=PROTECT`) | Archive the supplier, cancel the order |
| Glyph warnings from WeasyPrint | A letter none of our three fonts has | Check the font chain in `po_pdf.html` |
| "This file can't be opened." for a real photo | An iPhone HEIC file, sent without conversion | Take it as JPG; browsers convert when the box accepts only JPG |
| The PDF is in the wrong language | It uses the *order's* language, not yours | Change "Language of the order" |
| A test finds an amount "missing" from the page | Indian grouping: `₹1,25,000.00` | Compare with the `inr` format |
| `GstRate matching query does not exist` in a `transaction=True` test | Such tests empty every table afterwards, rates included | `seed_gst_rates()` first |

## 9. Exercises (optional, each on its own `exercise/*` branch)

1. Add "Card" to the ways a payment can be made. How many files change, and does the database
   need a migration? Why is there one, though no column changes?
2. Write a test that a receipt can't be saved with a bill date in the future, through the page.
3. In `receiving.py`, remove the `locked(order)` call and run the "Two people at once" tests.
   Which fail, and what would have happened in a real shop? Put it back.
4. Change one character of a share link's signature in the browser. Then find the line that
   refuses it.
5. `payments.with_due` uses two subqueries. Rewrite it with two `Sum()`s over joins, run
   `test_due_is_opening_plus_bills_minus_payments`, and explain the wrong number you get.
6. Make a photo with a location in it (most phones do), upload it as a bill, save it from the
   receipt's page, and compare the two files' details.
