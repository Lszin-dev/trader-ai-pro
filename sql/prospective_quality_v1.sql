-- Read-only prospective comparison. Freeze the cutoff before observing outcomes.
-- Existing lab rows must carry the V1 feature recorded before entry.
-- Do not combine profiles or expirations; no real settlement verification.
WITH base AS (
 SELECT expiration_minutes,direction,entry_at,status,
        features->'quality_hypotheses_v1' AS feature
 FROM public.laboratorio_horizontes_v1
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD'
 AND entry_at >= '2026-12-08 14:00:00+00'
 AND strategy_version IN ('lab-m1-timing-v1','lab-m5-trend-v1')
 AND ((strategy_version='lab-m1-timing-v1' AND expiration_minutes=1)
   OR (strategy_version='lab-m5-trend-v1' AND expiration_minutes=5))
), distinct_windows AS (
 SELECT expiration_minutes,direction,entry_at,
 CASE WHEN count(DISTINCT status)=1 THEN min(status) ELSE 'DIVERGENTE' END AS status,
 CASE WHEN count(*)=count(feature) AND count(DISTINCT feature)=1
      THEN min(feature::text)::jsonb END AS feature
 FROM base GROUP BY 1,2,3
), labeled AS (
 SELECT *,CASE
 WHEN feature->>'version'='quality-hypotheses-v1'
 AND feature->>'state'='observed' AND feature->'eligible'='true'::jsonb THEN 'APROVADO'
 WHEN feature->>'version'='quality-hypotheses-v1'
 AND feature->>'state'='observed' AND feature->'eligible'='false'::jsonb THEN 'REJEITADO'
 ELSE 'NAO_MEDIDO' END AS bucket
 FROM distinct_windows
)
SELECT expiration_minutes,direction,bucket,count(*) AS opportunities,
 count(*) FILTER (WHERE status='ACERTO') AS green,
 count(*) FILTER (WHERE status='ERRO') AS red,
 count(*) FILTER (WHERE status='EMPATE') AS ties,
 count(*) FILTER (WHERE status NOT IN ('ACERTO','ERRO','EMPATE')) AS other,
 count(DISTINCT (entry_at AT TIME ZONE 'America/Sao_Paulo')::date)
 FILTER (WHERE status IN ('ACERTO','ERRO')) AS decisive_days,
 round(100.0*count(*) FILTER (WHERE status='ACERTO')/
 nullif(count(*) FILTER (WHERE status IN ('ACERTO','ERRO')),0),2) AS simulated_accuracy
FROM labeled GROUP BY 1,2,3 ORDER BY 1,2,3;
