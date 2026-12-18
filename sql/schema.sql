BEGIN;
CREATE TABLE ingredients (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text NOT NULL UNIQUE CHECK(length(trim(name))>0), unit text NOT NULL CHECK(length(trim(unit))>0), stock numeric(12,2) NOT NULL DEFAULT 0 CHECK(stock>=0), threshold numeric(12,2) NOT NULL DEFAULT 0 CHECK(threshold>=0));
CREATE TABLE storage_locations (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text NOT NULL UNIQUE CHECK(length(trim(name))>0));
ALTER TABLE storage_locations ENABLE ROW LEVEL SECURITY;
INSERT INTO storage_locations(name) VALUES ('1층'),('2층'),('3층'),('야채칸');
CREATE TABLE inventory_lots (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ingredient_id bigint NOT NULL REFERENCES ingredients(id), received_at timestamptz NOT NULL DEFAULT now(), expires_on date, location text NOT NULL CHECK(length(trim(location))>0), initial_amount numeric(12,2) NOT NULL CHECK(initial_amount>0), remaining numeric(12,2) NOT NULL CHECK(remaining>=0 AND remaining<=initial_amount));
CREATE TABLE stock_adjustments (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ingredient_id bigint NOT NULL REFERENCES ingredients(id), lot_id bigint NOT NULL REFERENCES inventory_lots(id), before_amount numeric(12,2) NOT NULL CHECK(before_amount>=0), after_amount numeric(12,2) NOT NULL CHECK(after_amount>=0), reason text NOT NULL CHECK(length(trim(reason))>0), request_key uuid NOT NULL UNIQUE, request_hash text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
ALTER TABLE stock_adjustments ENABLE ROW LEVEL SECURITY;
CREATE TABLE stock_usages (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ingredient_id bigint NOT NULL REFERENCES ingredients(id), amount numeric(12,2) NOT NULL CHECK(amount>0), policy text NOT NULL CHECK(policy IN ('FIFO','FEFO')), request_key uuid NOT NULL UNIQUE, request_hash text NOT NULL, note text NOT NULL DEFAULT '', status text NOT NULL DEFAULT 'CONFIRMED' CHECK(status IN ('CONFIRMED','CANCELLED')), created_at timestamptz NOT NULL DEFAULT now(), cancelled_at timestamptz, CHECK((status='CANCELLED')=(cancelled_at IS NOT NULL)));
CREATE TABLE usage_lot_allocations (usage_id bigint NOT NULL REFERENCES stock_usages(id), lot_id bigint NOT NULL REFERENCES inventory_lots(id), amount numeric(12,2) NOT NULL CHECK(amount>0), PRIMARY KEY(usage_id,lot_id));
CREATE TABLE stock_movements (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, ingredient_id bigint NOT NULL REFERENCES ingredients(id), lot_id bigint REFERENCES inventory_lots(id), usage_id bigint REFERENCES stock_usages(id), delta numeric(12,2) NOT NULL CHECK(delta<>0), reason text NOT NULL CHECK(reason IN ('RECEIPT','DISPOSE','USE','USE_CANCEL')), created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX idx_inventory_lots_fifo ON inventory_lots(ingredient_id,received_at,id) WHERE remaining>0;
CREATE INDEX idx_inventory_lots_expiry ON inventory_lots(expires_on) WHERE remaining>0;
CREATE INDEX idx_stock_usages_created ON stock_usages(created_at DESC,id DESC);
CREATE INDEX idx_movements_ingredient_created ON stock_movements(ingredient_id,created_at DESC);
CREATE INDEX idx_movements_created_id ON stock_movements(created_at DESC,id DESC);
ALTER TABLE ingredients ADD COLUMN archived_at timestamptz;

CREATE TABLE pickup_slots (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, starts_at timestamptz NOT NULL UNIQUE, ends_at timestamptz NOT NULL CHECK(ends_at>starts_at), capacity integer NOT NULL CHECK(capacity>0), reserved integer NOT NULL DEFAULT 0 CHECK(reserved>=0 AND reserved<=capacity));
CREATE TABLE reservations (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, slot_id bigint NOT NULL REFERENCES pickup_slots(id), ingredient_id bigint NOT NULL REFERENCES ingredients(id), amount numeric(12,2) NOT NULL CHECK(amount>0), policy text NOT NULL CHECK(policy IN ('FIFO','FEFO')), note text NOT NULL DEFAULT '', request_key uuid NOT NULL UNIQUE, request_hash text NOT NULL, status text NOT NULL DEFAULT 'CONFIRMED' CHECK(status IN ('CONFIRMED','CANCELLED')), created_at timestamptz NOT NULL DEFAULT now(), cancelled_at timestamptz, CHECK((status='CANCELLED')=(cancelled_at IS NOT NULL)));
CREATE TABLE reservation_lot_allocations (reservation_id bigint NOT NULL REFERENCES reservations(id), lot_id bigint NOT NULL REFERENCES inventory_lots(id), amount numeric(12,2) NOT NULL CHECK(amount>0), PRIMARY KEY(reservation_id,lot_id));
ALTER TABLE stock_movements DROP CONSTRAINT stock_movements_reason_check;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movements_reason_check CHECK(reason IN ('RECEIPT','DISPOSE','USE','USE_CANCEL','RESERVE','RESERVE_CANCEL','ADJUSTMENT'));
ALTER TABLE stock_movements ADD COLUMN reservation_id bigint REFERENCES reservations(id);
CREATE INDEX idx_reservations_slot ON reservations(slot_id,status);
CREATE INDEX idx_reservations_created ON reservations(created_at DESC,id DESC);
COMMIT;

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

CREATE TABLE IF NOT EXISTS app_users (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 username text NOT NULL UNIQUE CHECK(username ~ '^[a-z0-9_.-]{3,40}$'),
 password_hash text NOT NULL CHECK(length(password_hash)>0),
 role text NOT NULL CHECK(role IN ('admin','staff')),
 active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE app_users ENABLE ROW LEVEL SECURITY;
