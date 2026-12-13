BEGIN;
ALTER TABLE ingredients ADD COLUMN unit_revision integer NOT NULL DEFAULT 0 CHECK(unit_revision>=0);
ALTER TABLE stock_usages ADD COLUMN unit_snapshot text;
ALTER TABLE stock_movements ADD COLUMN unit_snapshot text;
ALTER TABLE stock_adjustments ADD COLUMN unit_snapshot text;
ALTER TABLE reservations ADD COLUMN unit_snapshot text;
UPDATE stock_usages t SET unit_snapshot=i.unit FROM ingredients i WHERE i.id=t.ingredient_id;
UPDATE stock_movements t SET unit_snapshot=i.unit FROM ingredients i WHERE i.id=t.ingredient_id;
UPDATE stock_adjustments t SET unit_snapshot=i.unit FROM ingredients i WHERE i.id=t.ingredient_id;
UPDATE reservations t SET unit_snapshot=i.unit FROM ingredients i WHERE i.id=t.ingredient_id;
ALTER TABLE stock_usages ALTER COLUMN unit_snapshot SET NOT NULL;
ALTER TABLE stock_movements ALTER COLUMN unit_snapshot SET NOT NULL;
ALTER TABLE stock_adjustments ALTER COLUMN unit_snapshot SET NOT NULL;
ALTER TABLE reservations ALTER COLUMN unit_snapshot SET NOT NULL;
CREATE FUNCTION capture_history_unit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.unit_snapshot IS NULL THEN
    SELECT unit INTO NEW.unit_snapshot FROM ingredients WHERE id=NEW.ingredient_id;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER stock_usages_unit BEFORE INSERT ON stock_usages FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TRIGGER stock_movements_unit BEFORE INSERT ON stock_movements FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TRIGGER stock_adjustments_unit BEFORE INSERT ON stock_adjustments FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TRIGGER reservations_unit BEFORE INSERT ON reservations FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TABLE ingredient_unit_changes (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 ingredient_id bigint NOT NULL REFERENCES ingredients(id),
 old_unit text NOT NULL, new_unit text NOT NULL,
 old_stock numeric(12,2) NOT NULL, new_stock numeric(12,2) NOT NULL,
 changed_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE ingredient_unit_changes ENABLE ROW LEVEL SECURITY;
COMMIT;
