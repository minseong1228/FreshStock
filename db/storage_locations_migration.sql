CREATE TABLE IF NOT EXISTS public.storage_locations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (length(trim(name)) > 0)
);
ALTER TABLE public.storage_locations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.storage_locations FROM anon, authenticated;
INSERT INTO public.storage_locations(name)
VALUES ('1층'), ('2층'), ('3층'), ('야채칸') ON CONFLICT (name) DO NOTHING;
INSERT INTO public.storage_locations(name)
SELECT DISTINCT location FROM public.inventory_lots
WHERE location IS NOT NULL AND length(trim(location)) > 0
ON CONFLICT (name) DO NOTHING;
