select direction,expiration_minutes,case when features#>>'{extension_guard_v1,state}'='observed' then features#>>'{extension_guard_v1,eligible}' else 'unknown' end extension_group,
status,count(*) n from public.laboratorio_horizontes_v1 where features ? 'extension_guard_v1' group by 1,2,3,4 order by 1,2,3,4;
select direction,expiration_minutes,coalesce(features#>>'{ws_settlement_v1,state}','pending_or_missing') ws_state,
coalesce(features#>>'{ws_settlement_v1,agree}','unknown') agree,count(*) n from public.laboratorio_horizontes_v1 where features ? 'extension_guard_v1' group by 1,2,3,4 order by 1,2,3,4;
