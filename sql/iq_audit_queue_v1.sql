-- IQ historical audit planning. READ ONLY. Run in the administrative SQL editor.
-- No network, orders, data mutation, or authorization for automated collection.
-- UTC cutoff is conservative: only complete minutes older than 30 minutes.
-- Seven calendar days in Brasilia reflect the public quote page's displayed window;
-- actual quote availability and settlement semantics remain unverified.
WITH eligible AS (
    SELECT p.provider, p.ativo, p.strategy_version, p.candle_time,
           p.expiration_minutes, p.direction, p.entry_at, p.target_at,
           p.status, p.entry_price, p.final_price,
           EXISTS (
               SELECT 1 FROM public.validacoes_iq_v1 v
               WHERE v.provider=p.provider AND v.ativo=p.ativo
                 AND v.strategy_version=p.strategy_version
                 AND v.candle_time=p.candle_time
                 AND v.expiration_minutes=p.expiration_minutes
                 AND v.method_version='MID_EXACT_SECOND_V1'
           ) AS already_validated
    FROM public.pesquisa_sinais p
    WHERE p.provider='twelvedata' AND p.ativo='FOREX:EURUSD'
      AND p.status IN ('ACERTO','ERRO','EMPATE')
      AND p.expiration_minutes IN (1,5) AND p.direction IN ('CALL','PUT')
      AND p.entry_at >= ((now() AT TIME ZONE 'America/Sao_Paulo')::date - 7)::timestamp AT TIME ZONE 'America/Sao_Paulo'
      AND p.target_at < date_trunc('minute',now()-interval '30 minutes')
      AND p.entry_at=date_trunc('second',p.entry_at)
      AND p.target_at=p.entry_at+p.expiration_minutes*interval '1 minute'
      AND p.entry_price>0 AND p.entry_price<100
      AND p.final_price>0 AND p.final_price<100
), events AS (
    SELECT entry_at AS quote_at FROM eligible WHERE NOT already_validated
    UNION
    SELECT target_at FROM eligible WHERE NOT already_validated
), evidence AS (
    SELECT entry_at AS quote_at,iq_entry AS price FROM public.validacoes_iq_v1
    WHERE ativo='FOREX:EURUSD' AND iq_active_id=1 AND method_version='MID_EXACT_SECOND_V1'
    UNION ALL
    SELECT target_at,iq_final FROM public.validacoes_iq_v1
    WHERE ativo='FOREX:EURUSD' AND iq_active_id=1 AND method_version='MID_EXACT_SECOND_V1'
), grouped AS (
    SELECT quote_at,count(DISTINCT price) AS distinct_prices,min(price) AS reference_price
    FROM evidence GROUP BY quote_at
)
SELECT e.quote_at,
       e.quote_at AT TIME ZONE 'America/Sao_Paulo' AS horario_brasilia,
       CASE WHEN g.distinct_prices=1 THEN 'REFERENCIA_EXISTENTE'
            WHEN g.distinct_prices>1 THEN 'CONFLITO_REVISAR'
            ELSE 'PENDENTE' END AS audit_status,
       CASE WHEN g.distinct_prices=1 THEN g.reference_price END AS reference_price
FROM events e LEFT JOIN grouped g USING (quote_at)
ORDER BY e.quote_at;
