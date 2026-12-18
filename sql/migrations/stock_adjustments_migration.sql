BEGIN;
CREATE TABLE public.stock_adjustments (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 ingredient_id bigint NOT NULL REFERENCES public.ingredients(id),
 lot_id bigint NOT NULL REFERENCES public.inventory_lots(id),
 before_amount numeric(12,2) NOT NULL CHECK(before_amount >= 0),
 after_amount numeric(12,2) NOT NULL CHECK(after_amount >= 0),
 reason text NOT NULL CHECK(length(trim(reason)) > 0),
 request_key uuid NOT NULL UNIQUE, request_hash text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.stock_adjustments ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.stock_adjustments FROM anon, authenticated;
ALTER TABLE public.stock_movements DROP CONSTRAINT stock_movements_reason_check;
ALTER TABLE public.stock_movements ADD CONSTRAINT stock_movements_reason_check CHECK(reason IN ('RECEIPT','DISPOSE','USE','USE_CANCEL','RESERVE','RESERVE_CANCEL','ADJUSTMENT'));
COMMIT;
