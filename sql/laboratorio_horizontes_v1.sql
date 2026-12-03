-- Already applied to hosted project on 03/12/2026; idempotent setup.
begin;
create table if not exists public.laboratorio_horizontes_v1 (
  like public.pesquisa_sinais including defaults including constraints including indexes,
  eligible boolean not null,
  constraint laboratorio_version_check check (strategy_version in ('lab-m1-timing-v1','lab-m5-trend-v1')),
  constraint laboratorio_expiry_check check ((strategy_version='lab-m1-timing-v1' and expiration_minutes=1) or (strategy_version='lab-m5-trend-v1' and expiration_minutes=5))
);
alter table public.laboratorio_horizontes_v1 enable row level security;
revoke all on public.laboratorio_horizontes_v1 from public, anon, authenticated, service_role;
grant select, insert, update on public.laboratorio_horizontes_v1 to service_role;
create index if not exists laboratorio_horizontes_pending_idx on public.laboratorio_horizontes_v1 (provider,ativo,target_at) where status='PENDENTE';
commit;
