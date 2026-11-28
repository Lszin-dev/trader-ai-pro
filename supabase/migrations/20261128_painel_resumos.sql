-- Public dashboard: only aggregated statistics. No raw table access is granted.
DO $migration$
BEGIN
  CREATE OR REPLACE FUNCTION public.trader_historico_resumo(p_expiracao integer, p_semanal boolean)
  RETURNS jsonb
  LANGUAGE sql STABLE SECURITY DEFINER
  SET search_path = ''
  AS $fn$
    WITH c AS (
      SELECT
        count(*) FILTER (WHERE resultado = 'ACERTO') AS acertos,
        count(*) FILTER (WHERE resultado = 'ERRO') AS erros,
        count(*) FILTER (WHERE resultado = 'EMPATE') AS empates,
        count(*) FILTER (WHERE resultado = 'AGUARDANDO') AS pendentes
      FROM public.historico_sinais
      WHERE expiracao_minutos = p_expiracao
        AND p_expiracao IN (1,5)
        AND (NOT p_semanal OR
          (CASE WHEN resultado = 'AGUARDANDO' THEN horario_entrada ELSE horario_resultado END)
          >= (date_trunc('week', now() AT TIME ZONE 'America/Sao_Paulo') AT TIME ZONE 'America/Sao_Paulo'))
    )
    SELECT jsonb_build_object('acertos',acertos,'erros',erros,'empates',empates,
      'pendentes',pendentes,'total',acertos+erros+empates,
      'taxa',round(100.0*acertos/nullif(acertos+erros,0),2))
    FROM c;
  $fn$;

  CREATE OR REPLACE FUNCTION public.trader_pesquisa_resumo()
  RETURNS jsonb
  LANGUAGE sql STABLE SECURITY DEFINER
  SET search_path = ''
  AS $fn$
    WITH c AS (
      SELECT e.expiry,
        count(s.status) FILTER (WHERE s.status = 'ACERTO') AS acertos,
        count(s.status) FILTER (WHERE s.status = 'ERRO') AS erros,
        count(s.status) FILTER (WHERE s.status = 'EMPATE') AS empates,
        count(s.status) FILTER (WHERE s.status = 'PENDENTE') AS pendentes,
        count(s.status) FILTER (WHERE s.status = 'SEM_DADOS') AS sem_dados
      FROM (VALUES (1),(5)) AS e(expiry)
      LEFT JOIN public.pesquisa_sinais s
        ON s.expiration_minutes = e.expiry
        AND s.provider = 'twelvedata' AND s.ativo = 'FOREX:EURUSD'
        AND s.strategy_version = 'technical-v2.1'
      GROUP BY e.expiry
    )
    SELECT jsonb_object_agg(expiry::text,jsonb_build_object(
      'ACERTO',acertos,'ERRO',erros,'EMPATE',empates,'PENDENTE',pendentes,
      'SEM_DADOS',sem_dados,'taxa',round(100.0*acertos/nullif(acertos+erros,0),2)))
    FROM c;
  $fn$;

  REVOKE ALL ON FUNCTION public.trader_historico_resumo(integer,boolean) FROM PUBLIC;
  REVOKE ALL ON FUNCTION public.trader_pesquisa_resumo() FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION public.trader_historico_resumo(integer,boolean) TO anon, authenticated, service_role;
  GRANT EXECUTE ON FUNCTION public.trader_pesquisa_resumo() TO anon, authenticated, service_role;
END;
$migration$;
