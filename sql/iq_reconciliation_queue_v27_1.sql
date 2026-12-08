-- Read-only queue: chart-price comparison only; never change original results.
WITH trials AS (
 SELECT provider,ativo,entry_at,target_at,expiration_minutes,direction,
 min(status) AS status,min(entry_price) AS entry_price,min(final_price) AS final_price,count(*) AS profile_rows
 FROM public.pesquisa_sinais
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD'
 AND entry_at >= '2026-12-07 00:00:00-03' AND target_at<=now()-interval '30 minutes'
 AND expiration_minutes IN (1,5) AND direction IN ('CALL','PUT')
 GROUP BY provider,ativo,entry_at,target_at,expiration_minutes,direction
 HAVING count(DISTINCT status)=1 AND min(status) IN ('ACERTO','ERRO','EMPATE')
 AND count(entry_price)=count(*) AND count(final_price)=count(*)
 AND count(DISTINCT entry_price)=1 AND count(DISTINCT final_price)=1
 AND min(entry_price)>0 AND min(final_price)>0
), queue AS (
 SELECT t.*,round(((final_price-entry_price)*10000*CASE direction WHEN 'CALL' THEN 1 ELSE -1 END)::numeric,5) AS signed_pips
 FROM trials t
 WHERE NOT EXISTS (SELECT 1 FROM public.validacoes_iq_v1 v
 WHERE v.provider=t.provider AND v.ativo=t.ativo AND v.entry_at=t.entry_at
 AND v.target_at=t.target_at AND v.direction=t.direction AND v.expiration_minutes=t.expiration_minutes
 AND v.method_version='MID_EXACT_SECOND_V1' AND v.original_entry=t.entry_price::numeric
 AND v.original_final=t.final_price::numeric AND v.original_status=t.status)
)
SELECT entry_at,target_at,entry_at AT TIME ZONE 'America/Sao_Paulo' AS entry_brt,
 expiration_minutes,direction,status,signed_pips,profile_rows,
 CASE WHEN abs(signed_pips)<=0.5 THEN 1 WHEN status='ERRO' THEN 2 ELSE 3 END AS priority
FROM queue ORDER BY priority,entry_at DESC,expiration_minutes;
