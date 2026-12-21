-- Private, read-only evidence for the bounded pilot. Legacy joint receipts excluded.
CREATE VIEW public.m1_demo_review_v1 WITH (security_invoker=true) AS
WITH alerts AS (
 SELECT payload p,created_at,(payload->>'entry')::timestamptz t,
        payload->>'model' model, payload->>'direction' side,
        (payload#>>'{sources,0,1}')::timestamptz observed
 FROM public.telegram_delivery_v1
 WHERE kind='market' AND state='sent' AND delivery_key='m1demo:'||(payload->>'reference')
 AND payload->>'expiry'='1' AND jsonb_array_length(payload->'sources')=1
 AND payload->>'model'=payload#>>'{sources,0,0}'
), candidates AS (
 SELECT strategy_version,entry_at,observed_at,direction,status,evaluated_at
 FROM public.pesquisa_sinais WHERE provider='twelvedata' AND ativo='FOREX:EURUSD'
 AND expiration_minutes=1 AND target_at=entry_at+interval '1 minute'
 UNION ALL
 SELECT strategy_version,entry_at,observed_at,direction,status,evaluated_at
 FROM public.laboratorio_horizontes_v1 WHERE provider='twelvedata' AND ativo='FOREX:EURUSD'
 AND expiration_minutes=1 AND eligible AND target_at=entry_at+interval '1 minute'
)
SELECT p->>'reference' ref,model,side,t entry_at,(t AT TIME ZONE 'America/Sao_Paulo')::date day_brt,
 round(extract(epoch from t-created_at),2) claim_lead_seconds,
 round(extract(epoch from created_at-observed),2) observation_to_claim_seconds,
 c.outcome simulated,c.settled,
 votes.green,votes.red,votes.tie,votes.skipped,
 CASE WHEN votes.choices>1 THEN 'DIVERGENTE' WHEN votes.choices=1 THEN votes.answer
 WHEN votes.skipped>0 THEN 'NAO_ENTREI' ELSE 'SEM_FEEDBACK' END reported_demo
FROM alerts a CROSS JOIN LATERAL (
 SELECT CASE WHEN count(*)=1 THEN min(status) ELSE 'CONFERIR' END outcome,max(evaluated_at) settled
 FROM candidates b WHERE b.strategy_version=a.model AND b.entry_at=a.t
 AND b.direction=a.side AND b.observed_at=a.observed
) c CROSS JOIN LATERAL (
 SELECT count(*) FILTER (WHERE value->>'choice'='GREEN') green,
 count(*) FILTER (WHERE value->>'choice'='RED') red,
 count(*) FILTER (WHERE value->>'choice'='EMPATE') tie,
 count(*) FILTER (WHERE value->>'choice'='NAO_ENTREI') skipped,
 count(DISTINCT value->>'choice') FILTER (WHERE value->>'choice'<>'NAO_ENTREI') choices,
 min(value->>'choice') FILTER (WHERE value->>'choice'<>'NAO_ENTREI') answer
 FROM jsonb_each(coalesce(p->'demo_replies','{}'::jsonb))
) votes;
REVOKE ALL ON public.m1_demo_review_v1 FROM PUBLIC,anon,authenticated;
GRANT SELECT ON public.m1_demo_review_v1 TO service_role;
CREATE FUNCTION public.m1_demo_locks_v1(p_day date) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path='' AS $$
 WITH runs AS (
 SELECT model,simulated, count(*) FILTER(WHERE simulated='ERRO') OVER (
 PARTITION BY model ORDER BY entry_at,ref ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) losses
 FROM public.m1_demo_review_v1 WHERE day_brt=p_day
 AND simulated IN ('ACERTO','ERRO','EMPATE') AND settled<=now()
 )
 SELECT coalesce(jsonb_agg(DISTINCT model),'[]'::jsonb) FROM runs WHERE losses=3;
$$;
REVOKE ALL ON FUNCTION public.m1_demo_locks_v1(date) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.m1_demo_locks_v1(date) TO service_role;
CREATE FUNCTION public.m1_demo_vote_v1(p_ref text,p_chat text,p_message bigint,p_voter text,p_choice text,p_update bigint)
RETURNS text LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE r jsonb; ts timestamptz;
BEGIN
 IF NOT coalesce(p_ref ~ '^[0-9a-f]{12}$' AND p_voter ~ '^[0-9a-f]{64}$'
 AND p_choice IN ('GREEN','RED','EMPATE','NAO_ENTREI') AND p_update>=0 AND p_message>0,false)
 THEN RETURN 'invalid'; END IF;
 SELECT payload INTO r FROM public.telegram_delivery_v1
 WHERE delivery_key='m1demo:'||p_ref AND kind='market' AND state='sent'
 AND payload->>'reference'=p_ref AND payload->>'expiry'='1' AND payload ? 'model'
 AND payload#>>'{telegram_message,chat_id}'=p_chat
 AND payload#>>'{telegram_message,message_id}'=p_message::text FOR UPDATE;
 IF NOT FOUND THEN RETURN 'invalid'; END IF;
 ts:=(r->>'entry')::timestamptz;
 IF ts IS NULL OR now()>=ts+interval '24 hours' THEN RETURN 'expired'; END IF;
 IF now()<ts+interval '1 minute' THEN RETURN 'early'; END IF;
 IF coalesce((r#>>ARRAY['demo_replies',p_voter,'seq'])::bigint,-1)>=p_update THEN RETURN 'duplicate'; END IF;
 UPDATE public.telegram_delivery_v1 SET payload=jsonb_set(r,'{demo_replies}',
 coalesce(r->'demo_replies','{}'::jsonb)||jsonb_build_object(p_voter,
 jsonb_build_object('choice',p_choice,'seq',p_update,'received_at',now())))
 WHERE delivery_key='m1demo:'||p_ref;
 RETURN 'saved';
END; $$;
REVOKE ALL ON FUNCTION public.m1_demo_vote_v1(text,text,bigint,text,text,bigint) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.m1_demo_vote_v1(text,text,bigint,text,text,bigint) TO service_role;
NOTIFY pgrst, 'reload schema';
