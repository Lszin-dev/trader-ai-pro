-- Diagnostic only, BRT. Existing M5 candidates include rejected observations.
WITH a AS (
 SELECT entry_at,direction,status,eligible,features->'filter_checks' f,
 (features#>>'{metrics,trend_consistency_5m}')::numeric trend,
 CASE WHEN entry_at<'2026-12-24 03:00Z' THEN 'before'
 WHEN entry_at<'2026-12-25 03:00Z' THEN '24' ELSE 'later' END period
 FROM public.laboratorio_horizontes_v1 WHERE strategy_version='lab-m5-trend-v1'
 AND provider='twelvedata' AND ativo='FOREX:EURUSD' AND expiration_minutes=5
 AND observed_at<entry_at AND target_at=entry_at+interval '5 minutes'
 AND entry_at>='2026-12-03 03:00Z' AND entry_at<'2026-12-28 20:00Z'
), b AS (
 SELECT *, f @> '{"ema_5m":true,"price_5m":true,"macd_5m":true,"momentum_1m":true,"ema_gap_at_least_0_30_atr":true}'::jsonb core
 FROM a
)
SELECT period,direction,rule,count(*) filter(where status='ACERTO') g,
 count(*) filter(where status='ERRO') r,count(*) filter(where status='EMPATE') ties
FROM b CROSS JOIN LATERAL (VALUES ('base',eligible),('extra2',not eligible and core and trend>=66.6),
 ('extra1',not eligible and core and trend<66.6)) trials(rule,keep)
WHERE keep GROUP BY 1,2,3 ORDER BY 1,2,3;
