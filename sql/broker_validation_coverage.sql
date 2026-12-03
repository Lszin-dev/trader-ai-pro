-- Read-only private validation coverage for delivered signals; no simulated outcome is broker evidence.
with sent as (
    select payload->>'reference' ref,(payload->>'entry')::timestamptz entry_at
    from public.telegram_delivery_v1
    where kind='signal' and state='sent'
), expiries as (
    select sent.*, e as expiration_minutes
    from sent cross join (values(1),(5)) v(e)
    where entry_at+e*interval '1 minute'<=now()
)
select (e.entry_at at time zone 'America/Sao_Paulo')::date dia,e.expiration_minutes,
       count(*) vencidos,count(b.signal_reference) comparados,
       count(*)-count(b.signal_reference) nao_verificados,
       count(*) filter(where b.provider_result=b.broker_result) coincidentes,
       count(*) filter(where b.provider_result<>b.broker_result) divergentes,
       round(100.0*count(*) filter(where b.provider_result=b.broker_result)/
             nullif(count(b.signal_reference),0),2) concordancia_pct
from expiries e left join trader_diagnostics.broker_reconciliation_v1 b
on e.ref=b.signal_reference and e.expiration_minutes=b.expiration_minutes
group by 1,2 order by 1,2;
