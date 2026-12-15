select direction,expiration_minutes,case when features#>>'{extension_guard_v1,state}'='observed' then features#>>'{extension_guard_v1,eligible}' else 'unknown' end extension_group,
status,count(*) n from public.laboratorio_horizontes_v1 where features ? 'extension_guard_v1' group by 1,2,3,4 order by 1,2,3,4;
select direction,expiration_minutes,coalesce(features#>>'{ws_settlement_v1,state}','pending_or_missing') ws_state,
coalesce(features#>>'{ws_settlement_v1,agree}','unknown') agree,count(*) n from public.laboratorio_horizontes_v1 where features ? 'extension_guard_v1' group by 1,2,3,4 order by 1,2,3,4;

-- Diagnostic-only reports. Keep strategy versions, timeframes and outcomes separate.
-- Missing diagnostics are never counted as failures or successful signals.
select (entry_at at time zone 'America/Sao_Paulo')::date as local_day,
       strategy_version,expiration_minutes,direction,
       coalesce(features#>>'{quality_hypotheses_v1,state}','missing') as quality_state,
       coalesce(features#>>'{quality_hypotheses_v1,reason}','legacy_or_missing') as reason,
       status,count(*) as n
from public.laboratorio_horizontes_v1
where entry_at >= now()-interval '14 days'
group by 1,2,3,4,5,6,7 order by 1,2,3,4,5,6,7;

select (entry_at at time zone 'America/Sao_Paulo')::date as local_day,
       strategy_version,expiration_minutes,
       coalesce(features#>>'{price_sensitivity_v1,state}','missing') as margin_state,
       coalesce(features#>>'{price_sensitivity_v1,within_half_pip}','unknown') as half_pip,
       coalesce(features#>>'{price_sensitivity_v1,within_one_pip}','unknown') as one_pip,
       coalesce(features#>>'{price_sensitivity_v1,transport_comparison}','unknown') as comparison_state,
       status,count(*) as n
from public.laboratorio_horizontes_v1
where entry_at >= now()-interval '14 days'
group by 1,2,3,4,5,6,7,8 order by 1,2,3,4,5,6,7,8;
