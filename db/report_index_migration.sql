CREATE INDEX IF NOT EXISTS idx_movements_created_id ON stock_movements(created_at DESC,id DESC);
