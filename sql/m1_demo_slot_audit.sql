-- Compare manual feedback and simulations by unique EUR/USD Digital M1 slot.
-- Read current votes, including corrections after Telegram result publication.
-- No verified broker fill, no promotion, no effect on training or loss locks.
WITH slots AS (
 SELECT entry_at, side, day_brt,
   CASE WHEN count(distinct simulated)=1 AND count(simulated)=count(*) THEN min(simulated) END candle,
   CASE WHEN bool_or(reported_demo='DIVERGENTE') OR
     count(distinct reported_demo) FILTER(WHERE reported_demo IN ('GREEN','RED','EMPATE'))>1
     THEN 'MIXED'
     ELSE min(reported_demo) FILTER(WHERE reported_demo IN ('GREEN','RED','EMPATE')) END demo
 FROM public.m1_demo_review_v1
 WHERE day_brt >= DATE '2026-12-21'
 GROUP BY 1,2,3
), paired AS (
 SELECT s.*, w.ws
 FROM slots s LEFT JOIN LATERAL (
   SELECT CASE WHEN count(*)=1 THEN min(l.features#>>'{ws_settlement_v1,ws_status}') END ws
   FROM public.laboratorio_horizontes_v1 l
   WHERE l.strategy_version='lab-m1-timing-v1' AND l.ativo='FOREX:EURUSD'
   AND l.provider='twelvedata' AND l.direction=s.side AND l.expiration_minutes=1
   AND l.entry_at=s.entry_at AND l.target_at=s.entry_at+interval '1 minute'
   AND l.features#>>'{ws_settlement_v1,state}'='observed'
   AND l.features#>>'{ws_settlement_v1,rest_status}'=s.candle
 ) w ON true
)
SELECT day_brt, candle,demo,ws,count(*) slots,false broker_verified
FROM paired GROUP BY 1,2,3,4 ORDER BY 1,2,3,4;
