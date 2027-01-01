-- EUR/USD M1, December 2026. Run each SELECT independently.
-- Retrospective only: both periods were inspected previously. No live recalibration.
-- Early = Dec 7-20 BRT. Later = Dec 21-30 BRT. Ties excluded.
-- Negative Brier delta favors adding score band. Do not sum across models.
-- EUR/USD paper trials in BRT; historical replay, no IQ settlement or publication.
WITH trials AS (
 SELECT strategy_version model,entry_at t,observed_at o,evaluated_at done,expiration_minutes m,direction side,status s,score,target_at expiry
 FROM public.pesquisa_sinais
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD' AND entry_at>='2026-12-07 03:00Z'
 AND strategy_version IN ('technical-v2.1','experimental-balanced-v1','experimental-exploratory-v1')
 UNION ALL
 SELECT strategy_version,entry_at,observed_at,evaluated_at,expiration_minutes,direction,status,score,target_at
 FROM public.laboratorio_horizontes_v1
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD' AND entry_at>='2026-12-07 03:00Z'
 AND registered_at < entry_at AND eligible AND strategy_version IN ('lab-independent-m1-v1','lab-m1-timing-v1','lab-independent-m5-v1','lab-m5-trend-v1')
), slots AS (
 SELECT *,count(*) over(partition by model,t) copies
 FROM trials WHERE m=1 AND t<'2026-12-31 03:00Z'
), valid AS (
 SELECT model,t,side,score>=90 hi, (s='ACERTO')::int y,
 t<'2026-12-21 03:00Z' early
 FROM slots WHERE copies=1 AND side IN ('CALL','PUT') AND o<t
 AND expiry=t+interval '1 minute' AND score BETWEEN 0 AND 100
 AND s IN ('ACERTO','ERRO') AND done>=expiry
 AND done < CASE WHEN t<'2026-12-21 03:00Z' THEN timestamptz '2026-12-21 03:00Z'
                 ELSE timestamptz '2026-12-31 03:00Z' END
), fit AS (
 SELECT model,side,hi,count(*) n,sum(y) g
 FROM valid WHERE early GROUP BY 1,2,3
), base AS (
 SELECT model,side,(sum(y)+1.0)/(count(*)+2) p FROM valid WHERE early GROUP BY 1,2
), replay AS (
 -- Compare direction-only with direction + score band. Shrink sparse bands
 -- toward direction-only with 20 pseudo-observations. No fitting on later rows.
 SELECT v.*,b.p, (coalesce(f.g,0)+20*b.p)/(coalesce(f.n,0)+20) calibrated
 FROM valid v LEFT JOIN base b USING(model,side) LEFT JOIN fit f USING(model,side,hi)
)
SELECT model,coalesce(side,'ALL') direction,early,
 count(*) filter(where not hi) low_n,sum(y) filter(where not hi) low_g,
 count(*) filter(where hi) high_n,sum(y) filter(where hi) high_g,
 count(p) filter(where not early) compared,
 round(avg(power(calibrated-y,2)-power(p-y,2)) filter(where not early),6) brier_delta
FROM replay GROUP BY GROUPING SETS ((model,side,early),(model,early))
ORDER BY 1,2,3;

-- Exploratory diagnosis of high scores beyond directional RSI limits.
-- Missing or invalid RSI is unknown, separate from false.
-- EUR/USD paper trials in BRT; historical replay, no IQ settlement or publication.
WITH trials AS (
 SELECT strategy_version model,entry_at t,observed_at o,evaluated_at done,expiration_minutes m,direction side,status s,score,target_at expiry,features f
 FROM public.pesquisa_sinais
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD' AND entry_at>='2026-12-07 03:00Z'
 AND strategy_version IN ('technical-v2.1','experimental-balanced-v1','experimental-exploratory-v1')
 UNION ALL
 SELECT strategy_version,entry_at,observed_at,evaluated_at,expiration_minutes,direction,status,score,target_at,features
 FROM public.laboratorio_horizontes_v1
 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD' AND entry_at>='2026-12-07 03:00Z'
 AND registered_at < entry_at AND eligible AND strategy_version IN ('lab-independent-m1-v1','lab-m1-timing-v1','lab-independent-m5-v1','lab-m5-trend-v1')
), slots AS (
 SELECT *,count(*) over(partition by model,t) copies
 FROM trials WHERE m=1 AND t<'2026-12-31 03:00Z'
), valid AS (
 SELECT model,t,side,score>=90 hi,(f#>>'{metrics,rsi_1m}')::numeric rsi, (s='ACERTO')::int y,
 t<'2026-12-21 03:00Z' early
 FROM slots WHERE copies=1 AND side IN ('CALL','PUT') AND o<t
 AND expiry=t+interval '1 minute' AND score BETWEEN 0 AND 100
 AND s IN ('ACERTO','ERRO') AND done>=expiry
 AND done < CASE WHEN t<'2026-12-21 03:00Z' THEN timestamptz '2026-12-21 03:00Z'
                 ELSE timestamptz '2026-12-31 03:00Z' END
), groups_rsi AS (
 SELECT *, CASE WHEN rsi between 0 and 100 THEN
 (side='CALL' and rsi>68) or (side='PUT' and rsi<32) END extended
 FROM valid WHERE hi
)
SELECT model,early,extended,count(*) n,sum(y) g FROM groups_rsi GROUP BY 1,2,3 ORDER BY 1,2,3;
