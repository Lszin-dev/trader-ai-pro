-- EUR/USD M5 paper results only. Rows overlap. Do not sum models or rules.
-- Compare resumption only against paired_baseline and paired_v1 on the same slots.
-- no_efficiency and recovery are retrospective ablations. Missing groups have no rows.
WITH base AS (
 SELECT strategy_version model, direction side,entry_at,status,
 features->'m5_resumption_v1' new_rule,features->'m5_continuation_v1' c,features->'exhaustion_v1' e,features->'m5_path_v1' p,
 count(*) over(partition by strategy_version,entry_at) copies
 FROM public.laboratorio_horizontes_v1
 WHERE ativo='FOREX:EURUSD' and provider='twelvedata' AND expiration_minutes=5 AND eligible
 AND observed_at<entry_at AND registered_at<entry_at AND target_at=entry_at+interval '5 minutes'
 AND strategy_version IN ('lab-m5-trend-v1','lab-independent-m5-v1')
)
, paired as (
 SELECT *, c->'checks' k FROM base WHERE copies=1 AND c->>'state'='observed'
 AND p->>'state'='observed' AND status IN ('ACERTO','ERRO','EMPATE')
 AND jsonb_typeof(c->'candidate')='boolean'
 AND c->'checks' ?& ARRAY['trend','distributed','follow_through','recent','persistence','efficiency']
), rules AS (
 SELECT *, k @> '{"trend":true,"distributed":true,"follow_through":true,"recent":true,"persistence":true}' AS no_eff,
 k @> '{"trend":true,"distributed":true,"follow_through":true}' AS recovery
 FROM paired
)
SELECT model,side,r.name,count(*) n,count(*) FILTER(WHERE status='ACERTO') green,
 count(*) FILTER(WHERE status='ERRO') red,count(*) FILTER(WHERE status='EMPATE') draws,
 count(*) FILTER(WHERE p->>'ahead_each_minute'='true') ahead,
 count(*) FILTER(WHERE p->>'strict_five'='true') strict_five
 FROM rules CROSS JOIN LATERAL (VALUES
 ('base',true),
 ('paired_baseline',new_rule->>'state'='observed'),
 ('paired_v1',new_rule->>'state'='observed' AND c->>'candidate'='true'),
 ('resumption',new_rule->>'state'='observed' AND new_rule->>'candidate'='true'),
 ('additional',new_rule->>'state'='observed' AND new_rule->>'candidate'='true' AND c->>'candidate'='false'), ('v1',c->'candidate'='true'::jsonb),
 ('no_efficiency',no_eff), ('recovery',recovery)
 ) r(name,pass) WHERE r.pass GROUP BY 1,2,3 ORDER BY 1,2,3;