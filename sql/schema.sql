-- FreshStock 스키마 (PostgreSQL 16)
-- 빈 DB에 한 번 실행합니다. 모든 테이블을 최종 형태의 CREATE TABLE로 정의하며 ALTER를 덧붙이지 않습니다.
-- 재고는 계정(app_users)마다 따로 관리합니다. 재료·보관 위치·로트는 owner_id로 소유자를 가지며,
-- 복합 FK (id, owner_id)로 다른 사용자의 재료나 보관 위치를 참조할 수 없게 막습니다.
BEGIN;

-- 1) 계정
CREATE TABLE app_users (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username      text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_.-]{3,40}$'),
  password_hash text NOT NULL CHECK (length(password_hash) > 0),
  role          text NOT NULL CHECK (role IN ('admin','staff')),
  active        boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- 2) 보관 위치: 사용자별 목록. 로트는 이름이 아니라 FK로 참조한다.
CREATE TABLE storage_locations (
  id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id bigint NOT NULL REFERENCES app_users(id),
  name     text NOT NULL CHECK (length(trim(name)) > 0),
  UNIQUE (owner_id, name),
  UNIQUE (id, owner_id)
);

-- 3) 식재료: stock은 로트 잔량 합계를 일부러 저장한 값(반정규화). 아래 지연 제약 트리거가 일치를 강제한다.
CREATE TABLE ingredients (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id      bigint NOT NULL REFERENCES app_users(id),
  name          text NOT NULL CHECK (length(trim(name)) > 0),
  unit          text NOT NULL CHECK (length(trim(unit)) > 0),
  stock         numeric(12,2) NOT NULL DEFAULT 0 CHECK (stock >= 0),
  threshold     numeric(12,2) NOT NULL DEFAULT 0 CHECK (threshold >= 0),
  unit_revision integer NOT NULL DEFAULT 0 CHECK (unit_revision >= 0),
  archived_at   timestamptz,
  UNIQUE (owner_id, name),
  UNIQUE (id, owner_id)
);

-- 4) 입고 로트 = 입고 1건. 입고 요청도 출고와 같이 request_key로 중복 저장을 막는다.
CREATE TABLE inventory_lots (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingredient_id  bigint NOT NULL,
  owner_id       bigint NOT NULL,
  location_id    bigint NOT NULL,
  received_at    timestamptz NOT NULL DEFAULT now(),
  received_by    bigint NOT NULL REFERENCES app_users(id),
  expires_on     date,
  initial_amount numeric(12,2) NOT NULL CHECK (initial_amount > 0),
  remaining      numeric(12,2) NOT NULL CHECK (remaining >= 0 AND remaining <= initial_amount),
  request_key    uuid NOT NULL UNIQUE,
  request_hash   text NOT NULL,
  FOREIGN KEY (ingredient_id, owner_id) REFERENCES ingredients(id, owner_id),
  FOREIGN KEY (location_id, owner_id) REFERENCES storage_locations(id, owner_id)
);

-- 5) 출고
CREATE TABLE stock_usages (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingredient_id bigint NOT NULL REFERENCES ingredients(id),
  amount        numeric(12,2) NOT NULL CHECK (amount > 0),
  unit_snapshot text NOT NULL,
  policy        text NOT NULL CHECK (policy IN ('FIFO','FEFO')),
  note          text NOT NULL DEFAULT '',
  request_key   uuid NOT NULL UNIQUE,
  request_hash  text NOT NULL,
  status        text NOT NULL DEFAULT 'CONFIRMED' CHECK (status IN ('CONFIRMED','CANCELLED')),
  used_by       bigint NOT NULL REFERENCES app_users(id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  cancelled_by  bigint REFERENCES app_users(id),
  cancelled_at  timestamptz,
  CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL)),
  CHECK ((status = 'CANCELLED') = (cancelled_by IS NOT NULL))
);

CREATE TABLE usage_lot_allocations (
  usage_id bigint NOT NULL REFERENCES stock_usages(id),
  lot_id   bigint NOT NULL REFERENCES inventory_lots(id),
  amount   numeric(12,2) NOT NULL CHECK (amount > 0),
  PRIMARY KEY (usage_id, lot_id)
);

-- 6) 재고 실사
CREATE TABLE stock_adjustments (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingredient_id bigint NOT NULL REFERENCES ingredients(id),
  lot_id        bigint NOT NULL REFERENCES inventory_lots(id),
  before_amount numeric(12,2) NOT NULL CHECK (before_amount >= 0),
  after_amount  numeric(12,2) NOT NULL CHECK (after_amount >= 0),
  unit_snapshot text NOT NULL,
  reason        text NOT NULL CHECK (length(trim(reason)) > 0),
  request_key   uuid NOT NULL UNIQUE,
  request_hash  text NOT NULL,
  adjusted_by   bigint NOT NULL REFERENCES app_users(id),
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- 7) 재고 변동 이력. actor_id가 NULL이면 서버가 자동 처리한 변동(유통기한 경과 폐기)이다.
CREATE TABLE stock_movements (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingredient_id bigint NOT NULL REFERENCES ingredients(id),
  lot_id        bigint REFERENCES inventory_lots(id),
  usage_id      bigint REFERENCES stock_usages(id),
  delta         numeric(12,2) NOT NULL CHECK (delta <> 0),
  unit_snapshot text NOT NULL,
  reason        text NOT NULL CHECK (reason IN ('RECEIPT','DISPOSE','USE','USE_CANCEL','ADJUSTMENT')),
  actor_id      bigint REFERENCES app_users(id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (reason = 'DISPOSE' OR actor_id IS NOT NULL)
);

-- 8) 단위 변경 이력
CREATE TABLE ingredient_unit_changes (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingredient_id bigint NOT NULL REFERENCES ingredients(id),
  old_unit      text NOT NULL,
  new_unit      text NOT NULL,
  old_stock     numeric(12,2) NOT NULL,
  new_stock     numeric(12,2) NOT NULL,
  changed_by    bigint NOT NULL REFERENCES app_users(id),
  changed_at    timestamptz NOT NULL DEFAULT now()
);

-- 인덱스
CREATE INDEX idx_ingredients_owner            ON ingredients(owner_id, id) WHERE archived_at IS NULL;
CREATE INDEX idx_inventory_lots_fifo          ON inventory_lots(ingredient_id, received_at, id) WHERE remaining > 0;
CREATE INDEX idx_inventory_lots_expiry        ON inventory_lots(owner_id, expires_on) WHERE remaining > 0;
CREATE INDEX idx_inventory_lots_location      ON inventory_lots(location_id) WHERE remaining > 0;
CREATE INDEX idx_stock_usages_created         ON stock_usages(created_at DESC, id DESC);
CREATE INDEX idx_stock_usages_ingredient      ON stock_usages(ingredient_id, created_at DESC);
CREATE INDEX idx_movements_ingredient_created ON stock_movements(ingredient_id, created_at DESC);
CREATE INDEX idx_movements_created_id         ON stock_movements(created_at DESC, id DESC);

-- 이력 행에 기록 당시 단위를 자동으로 남긴다.
CREATE FUNCTION capture_history_unit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.unit_snapshot IS NULL THEN
    SELECT unit INTO NEW.unit_snapshot FROM ingredients WHERE id = NEW.ingredient_id;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER stock_usages_unit      BEFORE INSERT ON stock_usages      FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TRIGGER stock_movements_unit   BEFORE INSERT ON stock_movements   FOR EACH ROW EXECUTE FUNCTION capture_history_unit();
CREATE TRIGGER stock_adjustments_unit BEFORE INSERT ON stock_adjustments FOR EACH ROW EXECUTE FUNCTION capture_history_unit();

-- 총재고(ingredients.stock) = 로트 잔량 합계를 DB가 강제한다.
-- 한 트랜잭션 안에서는 로트와 총재고를 차례로 바꾸므로 COMMIT 시점에 검사하는 지연 제약 트리거를 쓴다.
CREATE FUNCTION check_stock_matches_lots() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  target bigint;
  stored numeric;
  lot_sum numeric;
BEGIN
  -- NEW의 열은 테이블마다 다르므로 CASE 대신 IF로 나눈다(CASE는 두 분기를 모두 해석한다).
  IF TG_TABLE_NAME = 'ingredients' THEN
    target := NEW.id;
  ELSE
    target := NEW.ingredient_id;
  END IF;
  SELECT stock INTO stored FROM ingredients WHERE id = target;
  SELECT COALESCE(SUM(remaining), 0) INTO lot_sum FROM inventory_lots WHERE ingredient_id = target;
  IF stored IS DISTINCT FROM lot_sum THEN
    RAISE EXCEPTION '총재고(%)와 로트 잔량 합계(%)가 다릅니다. 재료 ID %', stored, lot_sum, target
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER ingredients_stock_matches_lots
  AFTER INSERT OR UPDATE OF stock ON ingredients
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_stock_matches_lots();
CREATE CONSTRAINT TRIGGER lots_stock_matches_ingredient
  AFTER INSERT OR UPDATE OF remaining, ingredient_id ON inventory_lots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_stock_matches_lots();

-- Supabase 공개 Data API(anon, authenticated)로는 읽을 수 없게 RLS를 켠다(정책 없음 = 거부).
ALTER TABLE app_users               ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_locations       ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingredients             ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_lots          ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_usages            ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_lot_allocations   ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_adjustments       ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_movements         ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingredient_unit_changes ENABLE ROW LEVEL SECURITY;

COMMIT;
