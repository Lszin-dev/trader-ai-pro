-- Exact motivational body uniqueness across versions; keep all reservations.
create unique index if not exists telegram_preparation_body_unique
on public.telegram_delivery_v1 ((payload->>'preparation_body'))
where kind='market' and payload->>'preparation_body' is not null;