-- Read-only prospective results: do not treat missing features as failed filter.
select direction,expiration_minutes,
case when features#>>'{reversal_guard_v1,state}' is distinct from 'observed' then 'UNAVAILABLE'
     when features#>>'{reversal_guard_v1,eligible}'='true' then 'PASS' else 'FAIL' end as timing_group,
count(*) n,count(*) filter(where status='ACERTO') green,
count(*) filter(where status='ERRO') red,count(*) filter(where status='EMPATE') empate,
count(*) filter(where status='PENDENTE') pendente,count(*) filter(where status='SEM_DADOS') sem_dados,
round(100.0*count(*) filter(where status='ACERTO')/nullif(count(*) filter(where status in ('ACERTO','ERRO')),0),2) rate
from public.laboratorio_horizontes_v1
where features ? 'reversal_guard_v1'
group by 1,2,3 order by 1,2,3;
