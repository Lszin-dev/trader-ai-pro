create table if not exists public.forex_paper_v1 (
 reference text primary key, asset text not null check(asset='FOREX:EURUSD'),
 strategy_version text not null check(strategy_version='forex-cost-aware-v1'),
 side text not null check(side in ('COMPRA','VENDA')),
 observed_at timestamptz not null, candle_time timestamptz not null,
 registered_at timestamptz not null default clock_timestamp(),
 entry_at timestamptz not null, max_exit_at timestamptz not null,
 spread_pips numeric not null check(spread_pips>0), target_pips numeric not null check(target_pips>0),
 stop_pips numeric not null check(stop_pips>0), features jsonb not null default '{}'::jsonb,
 status text not null default 'PENDENTE' check(status in ('PENDENTE','ACERTO','ERRO','EMPATE','SEM_DADOS')),
 entry_mid numeric, exit_mid numeric, exit_at timestamptz, net_pips numeric, exit_reason text,evaluated_at timestamptz,
 alert_accepted boolean not null default false, telegram_message jsonb,result_attempted boolean not null default false,
 check(entry_at>observed_at and candle_time+interval '1 minute'<=observed_at),
 constraint forex_paper_registered_before_entry check(registered_at<entry_at),
 check(max_exit_at=entry_at+interval '5 minutes'),
 check(status not in ('ACERTO','ERRO','EMPATE') or (entry_mid>0 and exit_mid>0 and exit_at>entry_at and exit_at<=max_exit_at and net_pips is not null and evaluated_at is not null)),
 check(status<>'ACERTO' or net_pips>0),check(status<>'ERRO' or net_pips<0),check(status<>'EMPATE' or net_pips=0)
);
alter table public.forex_paper_v1 enable row level security;
revoke all on public.forex_paper_v1 from public,anon,authenticated,service_role;
grant select,insert,update on public.forex_paper_v1 to service_role;
create unique index if not exists forex_paper_one_pending_asset on public.forex_paper_v1(asset) where status='PENDENTE';
create index if not exists forex_paper_entry_idx on public.forex_paper_v1(entry_at);