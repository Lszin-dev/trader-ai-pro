-- The scheduled entry defines the BRT shift, including alerts sent before noon.
-- V1 remains available to the prior worker during rollout only.
CREATE FUNCTION public.m1_demo_shift_locks_v2(p_entry timestamptz) RETURNS jsonb
LANGUAGE sql STABLE STRICT SECURITY INVOKER SET search_path='' AS $$
 WITH boundary AS (
   SELECT date_bin(interval '6 hours', p_entry AT TIME ZONE 'America/Sao_Paulo',
                   timestamp '2000-01-01 00:00') AT TIME ZONE 'America/Sao_Paulo' AS starts
 ), runs AS (
   SELECT model,count(*) FILTER(WHERE simulated='ERRO') OVER (
     PARTITION BY model ORDER BY entry_at,ref ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
   ) losses
   FROM public.m1_demo_review_v1 CROSS JOIN boundary
   WHERE entry_at>=starts AND entry_at<p_entry
     AND simulated IN ('ACERTO','ERRO','EMPATE') AND settled<=least(now(),p_entry)
 )
 SELECT coalesce(jsonb_agg(DISTINCT model),'[]'::jsonb) FROM runs WHERE losses=3;
$$;
REVOKE ALL ON FUNCTION public.m1_demo_shift_locks_v2(timestamptz) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.m1_demo_shift_locks_v2(timestamptz) TO service_role;
NOTIFY pgrst, 'reload schema';
