CREATE TABLE IF NOT EXISTS app_users (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 username text NOT NULL UNIQUE CHECK(username ~ '^[a-z0-9_.-]{3,40}$'),
 password_hash text NOT NULL CHECK(length(password_hash)>0),
 role text NOT NULL CHECK(role IN ('admin','staff')),
 active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE app_users ENABLE ROW LEVEL SECURITY;
