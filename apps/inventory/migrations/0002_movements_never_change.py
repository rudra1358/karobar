"""Stock movements can't be changed or deleted, even by SQL (D-040).

The model already refuses in save() and delete(), but `StockMovement.objects.update()`,
`.delete()` on a queryset, or a hand-typed SQL statement would skip those. This
trigger runs inside PostgreSQL before any UPDATE or DELETE on the table and stops it,
for every role, including the owner role that runs migrations.

TRUNCATE (emptying the whole table) isn't blocked: tests need it to reset the
database, and the app never runs it.
"""

from django.db import migrations

CREATE = """
CREATE FUNCTION inventory_movement_never_changes() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Stock movements are never changed or deleted (D-040). Record a reversal.'
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER inventory_movement_never_changes
    BEFORE UPDATE OR DELETE ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION inventory_movement_never_changes();
"""

DROP = """
DROP TRIGGER inventory_movement_never_changes ON inventory_stockmovement;
DROP FUNCTION inventory_movement_never_changes();
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_items_and_stock")]

    operations = [migrations.RunSQL(CREATE, DROP)]
