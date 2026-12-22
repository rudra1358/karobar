# Phase 3: Items and stock — what we built and how it works

Phase 3 turns the app into a stock book. Every number on a stock page comes from one
place, the stock service (`apps/inventory/stock.py`), and every change it makes is a row
in a ledger that nobody can edit. Read this with the code open; each section names the
file to look at.

## 1. What exists now

- **Units, categories and locations** (`catalogue.py`, `catalogue_views.py`). Every business
  starts with 16 standard units and a "Main" location. Categories go one level deep
  ("Plumbing / Pipes"). The location pages stay out of the way until a second location
  exists.
- **Items** (`items.py`, `item_list.py`, `item_views.py`): add, change, archive, restore;
  automatic codes (`ITEM-0001`); search in English, Gujarati and Hindi; filters for
  category, location and low stock; the item page with stock per location and its history.
- **Stock pages** (`stock_views.py`): stock in, stock out, correct count, move between
  locations, undo an entry. Each one can start from Home with the item picker.
- **Excel**: download the items list (`export.py`), and import items or opening stock with a
  preview (`importing.py`, `import_views.py`).
- **First-login setup** gained "Language and units" and "Add your items" (D-048).
- **`check_stock`** adds up the ledger again and compares it with the balances;
  **`seed_dev_data`** makes a demo business.

## 2. The data model

```mermaid
erDiagram
    Business ||--o{ Location : has
    Business ||--o{ Unit : has
    Business ||--o{ Category : has
    Category |o--o{ Category : "inside (one level)"
    Business ||--o{ Item : has
    Item }o--|| Unit : "counted in"
    Item }o--o| Category : "in"
    Item ||--o{ StockLevel : "one per location"
    Location ||--o{ StockLevel : ""
    Item ||--o{ StockMovement : "ledger"
    Location ||--o{ StockMovement : ""
    StockMovement |o--o| StockMovement : "reverses"
    Business ||--o{ ImportJob : has
```

- `StockMovement` is the truth: quantity (+ in, − out), kind, unit cost, `balance_after`,
  and a `posting` id that groups the two rows of a move. An undo is a new movement whose
  `reverses` points at the one it cancels.
- `StockLevel` is a running total per item and location, kept so pages don't add up
  thousands of rows. `check_stock` proves it still matches the ledger.
- Quantities are `Decimal(14, 3)`, money `Decimal(14, 2)`. Never `float`: `0.1 + 0.2` is
  `0.30000000000000004` as a float, and `Decimal("0.1") + Decimal("0.2")` is `0.3`.

## 3. Django and PostgreSQL ideas, in the order you meet them

- **Data migrations** (`apps/gst/migrations`, `inventory/migrations/0003_...`): a migration can
  run Python (`RunPython`) as well as change tables. We use it to add GST rates, and the
  Main location and units for businesses that existed before Phase 3.
- **A database trigger** (`0002_movements_never_change.py`, `RunSQL`): PostgreSQL itself
  refuses `UPDATE` and `DELETE` on stock movements, for every database user. `save()` and
  `delete()` refuse too, but the trigger also stops a mistake made in `psql`. A wrong entry
  is undone with a new entry that reverses it.
- **Constraints**: "one default location per business" is a *partial* unique constraint
  (`UniqueConstraint(..., condition=Q(is_default=True))`). Names that must be unique
  "ignoring case" use `Lower("name")` in the constraint.
- **`transaction.atomic()` and savepoints**: an `atomic` block inside another one is a
  *savepoint*: if the inner part fails, only it is rolled back. The import adds each row
  in its own savepoint, so one bad row doesn't undo the other 47.
- **`select_for_update()`** locks rows until the transaction ends. A second request that
  wants the same rows waits. That is how two people taking the last 5 bags at the same
  moment can't both succeed (section 6).
- **`bulk_create(ignore_conflicts=True)`** and **`bulk_update()`**: many rows in one query. The
  first movement of an item at a location creates its `StockLevel` row this way, even if
  two requests try at once.
- **Subqueries in a list** (`item_list.py`): `Subquery(...)` with `OuterRef("pk")` adds
  "quantity in stock" to every item in one SQL query, instead of one query per row. The
  query-count tests fail if a template starts asking per row.
- **`pg_trgm` and ICU collations**: trigram similarity ranks "cemnt" close to "cement";
  `gu-x-icu` and `hi-x-icu` sort Gujarati and Hindi names the way a reader expects.
- **Template partials and htmx** (`pick_item.html`): `{% partialdef results %}` names a piece
  of a template. Typing in the picker sends `hx-get`; the view returns just that piece
  and htmx swaps it in. Without JavaScript the same form still works as a normal search.
- **A custom form field** (`apps/core/forms.py`, `NumberField`): `to_python()` turns
  "1,25,000", "₹ 395.50" or Gujarati digits into a `Decimal` before the usual checks.
- **File uploads** (`import_views.py`): the form needs `enctype="multipart/form-data"`, the
  file arrives in `request.FILES`, and Django gives the view an `UploadedFile`. We read it
  and keep only the rows (as a `JSONField` on `ImportJob`), never the file.
- **Downloads**: an `HttpResponse` with `Content-Disposition: attachment; filename="..."`.
- **Formsets** (setup's "Add your items"): `formset_factory(QuickItemForm, extra=5)` repeats
  one form five times. A row nobody touched is skipped (`has_changed()` is false), which
  is why each row's unit starts on "Pieces" as its field's `initial`.

## 4. Trace: a staff member records 12 bags used

`POST /stock/out/?item=0193f...` with `quantity=12`, `reason=stock_out_used`, and the
hidden `form_key`.

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as Middleware
    participant V as stock_out view
    participant F as StockOutForm
    participant S as stock.stock_out
    participant DB as PostgreSQL
    B->>M: POST /stock/out/?item=...
    M->>M: sign-in, business, scope(business=b)
    M->>V: request.business, request.membership
    V->>V: @permission_required("stock.adjust")
    V->>DB: Item for this business with that public ID (else 404)
    V->>F: is_valid(): number, location, reason
    V->>S: stock_out(item, location, 12, reason, key)
    S->>DB: BEGIN
    S->>DB: INSERT form key (a second tap fails here)
    S->>DB: SELECT item FOR UPDATE
    S->>DB: SELECT stock level FOR UPDATE
    S->>S: 50 - 12 = 38, not below 0
    S->>DB: INSERT movement, UPDATE level and average cost, INSERT activity
    S->>DB: COMMIT
    V->>B: 302 to the item page, toast "Recorded 12 bags out. In stock now: 38 bags."
```

The view is thin: it finds the item through `for_business` (a foreign or made-up ID is a
404), checks the form and calls the service. All the rules live in `_post()`.

## 5. Average cost (D-039)

The item keeps one average cost across all its locations. When stock comes in with a cost:

    new average = (Q × A + q × c) ÷ (Q + q)

Q is the quantity before, A the average before, q the quantity coming in, c its cost.
If Q is 0 or less, the new average is simply c.

Example from the browser journey: 10 bags of opening stock at ₹372, then 40 more at ₹380.
(10 × 372 + 40 × 380) ÷ 50 = 18,920 ÷ 50 = **₹378.40**.

- Stock in without a cost leaves the average alone.
- Stock out, moves and count corrections are valued at the current average and don't
  change it.
- Undoing a stock in takes it back out at its own cost (if anything is left).
- The average is rounded to 2 decimals, half up, once per entry.

## 6. Locks, in a fixed order

Two moves at the same moment, Shop → Godown and Godown → Shop, each need both stock-level
rows. If one locks the Shop row first and the other the Godown row first, each waits for
the other forever: a *deadlock*. PostgreSQL notices and kills one.

`_post()` always locks **items first, then stock levels, each sorted by ID**. Everyone queues
for the rows in the same order, so nobody holds one while waiting for another that
someone behind them holds. `_retry_on_deadlock` still retries up to 3 times, for the rare
case PostgreSQL picks a victim anyway. The threaded tests in `test_stock_concurrency.py`
run real parallel transactions to prove the totals stay right.

## 7. Import, in three stages

1. **Read** (`read()`): only `.xlsx` or `.csv`, 5 MB, 2,000 rows. openpyxl reads Excel
   through defusedxml, which refuses XML tricks like an entity that expands to gigabytes.
2. **Check** (`create_job()`): each row is checked against the business's units,
   categories, items and GST rates, loaded once. Nothing is saved but the `ImportJob`.
3. **Add** (`confirm()`): the job row is locked, so a second tap finds it already done.
   Each good row is added through `create_item` or `opening_stock`, the same services the
   pages use.

## 8. Common errors and what they mean

| You see | Why | Fix |
|---|---|---|
| `ScopeError: A scope on dimension(s) business needs to be active` | A tenant query outside a request (a test, a command) | `with scope(business=b):`, or `for_business(b)` inside one |
| `RuntimeError: _post() must run inside a transaction` | Called the private `_post` directly | Use `stock_in`, `stock_out`, … |
| `Stock movements are never changed or deleted (D-040). Record a reversal.` | The trigger: something tried to update or delete a movement | Undo it with `stock.undo()` (a new entry) |
| "Only 3 kg in stock…" on a form | The stock service refused to go below zero | Record the stock in first, or allow negative stock in Settings |
| "This was already saved." | The same form was sent twice (its key was used) | Nothing: the first one counted |
| A test passes alone but fails in the full run | Usually a number checked against the whole HTML, where random tokens live | Check the visible text, or a specific element |
| `AttributeError: 'function' object has no attribute 'items'` | A view named like a module it imports (`item_list`) | Import the module under another name (`as listing`) |

## 9. Exercises (optional, each on its own `exercise/*` branch)

1. Add a "Damaged" filter to the item history page. Which file decides the kinds?
2. Write a test that stock out of 2.5 pieces is refused, through the page, not the service.
3. Break the lock order on purpose (lock levels before items) and run
   `pytest apps/inventory/tests/test_stock_concurrency.py`. What fails, and why? Put it back.
4. Run `seed_dev_data`, then `check_stock`. Change one `StockLevel` in `psql`, run
   `check_stock` again, then `check_stock --fix`. Find the Activity entry it wrote.
5. Import a file with the same item twice. Read the message, then find the line in
   `importing.py` that produces it.
