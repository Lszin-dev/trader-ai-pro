begin;
set local lock_timeout='5s';
alter table public.laboratorio_horizontes_v1
 drop constraint laboratorio_version_check,
 drop constraint laboratorio_expiry_check,
 add constraint laboratorio_version_check check(strategy_version in ('lab-m1-timing-v1','lab-m5-trend-v1','lab-independent-m1-v1','lab-independent-m5-v1')),
 add constraint laboratorio_expiry_check check((strategy_version in ('lab-m1-timing-v1','lab-independent-m1-v1') and expiration_minutes=1) or (strategy_version in ('lab-m5-trend-v1','lab-independent-m5-v1') and expiration_minutes=5));
CREATE OR REPLACE FUNCTION public.refresh_dual_dashboard_v1()
 RETURNS void
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
declare
 start_day timestamptz := date_trunc('day',now() at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo';
 start_week timestamptz := date_trunc('week',now() at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo';
 result jsonb;
begin
 perform pg_catalog.pg_advisory_xact_lock(93278155);
 with periods(name,begin_at) as (values ('today',start_day),('week',start_week),('all','-infinity'::timestamptz)),
 d as (select direction,entry_at,expiration_minutes,
  case when count(distinct status)=1 then min(status) else 'DIVERGENTE' end status
  from public.pesquisa_sinais where provider='twelvedata' and ativo='FOREX:EURUSD'
  and strategy_version in ('technical-v2.1','experimental-balanced-v1','experimental-exploratory-v1')
  and entry_at<=now() group by direction,entry_at,expiration_minutes),
 digital as (select p.name period,d.direction,d.expiration_minutes expiry,d.status,count(*) n
 from periods p join d on d.entry_at>=p.begin_at group by 1,2,3,4),
 forex as (select p.name period,f.side,f.status,count(*) n,sum(f.net_pips) net_pips
 from periods p join public.forex_paper_v1 f on f.entry_at>=p.begin_at
 where f.entry_at<=now() group by 1,2,3),
 lab as (select p.name period,l.direction,l.expiration_minutes expiry,h.filter,h.bucket,l.status,count(*) n
 from periods p join public.laboratorio_horizontes_v1 l on l.entry_at>=p.begin_at
 cross join lateral (values
 (case when l.strategy_version in ('lab-independent-m1-v1','lab-independent-m5-v1') then 'Horizonte independente' else 'Horizonte' end,case when l.eligible then 'PASS' else 'FAIL' end),
 ('Reversão',case when l.features#>>'{reversal_guard_v1,state}'='observed' then case when l.features#>>'{reversal_guard_v1,eligible}'='true' then 'PASS' else 'FAIL' end else 'UNKNOWN' end),
 ('Extensão',case when l.features#>>'{extension_guard_v1,state}'='observed' then case when l.features#>>'{extension_guard_v1,eligible}'='true' then 'PASS' else 'FAIL' end else 'UNKNOWN' end),
 ('WS x REST',case when l.features#>>'{ws_settlement_v1,state}'='observed' and l.features#>>'{ws_settlement_v1,agree}' in ('true','false') then case when l.features#>>'{ws_settlement_v1,agree}'='true' then 'AGREE' else 'DISAGREE' end else 'UNKNOWN' end)
 ) h(filter,bucket)
 where l.provider='twelvedata' and l.ativo='FOREX:EURUSD' and l.entry_at<=now()
 and (l.strategy_version not in ('lab-independent-m1-v1','lab-independent-m5-v1') or h.filter='Horizonte independente') group by 1,2,3,4,5,6),
 telegram as (select p.name period,case when t.delivery_key like 'market:forex-entry:%' then 'Forex • observações'
 when t.delivery_key like 'market:forex-result:%' then 'Forex • resultados'
 when t.delivery_key like 'market:forex-daily:%' then 'Forex • relatórios'
 when t.kind='signal' then 'Digital • observações' when t.kind='result' then 'Digital • resultados'
 when t.kind='daily' then 'Digital • relatórios' else 'Sessões e preparação' end category,
 t.state,count(*) n from periods p join public.telegram_delivery_v1 t on t.created_at>=p.begin_at group by 1,2,3),
 audit as (select p.name period,count(a.observed_at) cycles,count(*) filter(where a.status='error') errors,
 count(*) filter(where a.diagnostics#>>'{research,source_integrity,state}'='observed') quote_audits,
 max(case when a.diagnostics#>>'{research,source_integrity,max_ws_vs_open_pips}' ~ '^[0-9]+(\.[0-9]+)?$' then (a.diagnostics#>>'{research,source_integrity,max_ws_vs_open_pips}')::numeric end) max_open_pips
 from periods p left join trader_diagnostics.cycle_audit a on a.observed_at>=p.begin_at and a.provider='twelvedata' and a.ativo='FOREX:EURUSD'
 group by p.name),
 digital_daily as (select (entry_at at time zone 'America/Sao_Paulo')::date as day,status,count(*) n from d where entry_at>=start_day-interval '29 days' group by 1,2),
 forex_daily as (select (entry_at at time zone 'America/Sao_Paulo')::date as day,status,count(*) n,sum(net_pips) net_pips from public.forex_paper_v1 where entry_at>=start_day-interval '29 days' and entry_at<=now() group by 1,2)
 select jsonb_build_object(
 'day',(start_day at time zone 'America/Sao_Paulo')::date,
 'digital',coalesce((select jsonb_agg(to_jsonb(digital)) from digital),'[]'::jsonb),
 'forex',coalesce((select jsonb_agg(to_jsonb(forex)) from forex),'[]'::jsonb),
 'labs',coalesce((select jsonb_agg(to_jsonb(lab)) from lab),'[]'::jsonb),
 'telegram',coalesce((select jsonb_agg(to_jsonb(telegram)) from telegram),'[]'::jsonb),
 'audit',coalesce((select jsonb_agg(to_jsonb(audit)) from audit),'[]'::jsonb),
 'digital_daily',coalesce((select jsonb_agg(to_jsonb(digital_daily)) from digital_daily),'[]'::jsonb),
 'forex_daily',coalesce((select jsonb_agg(to_jsonb(forex_daily)) from forex_daily),'[]'::jsonb),
 'broker',(select report||jsonb_build_object('updated_at',updated_at) from trader_diagnostics.broker_summary_v21 where id),
 'digital_total',(select count(*) from d)) into result;
 insert into public.trader_dual_snapshot_v1(id,report,updated_at) values(true,result,clock_timestamp())
 on conflict(id) do update set report=excluded.report,updated_at=excluded.updated_at;
end;
$function$;
commit;
