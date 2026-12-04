-- Private audit only; inspect first blocking condition, not an independent sample of trades.
select diagnostics#>>'{research,forex_state}' as state,count(*) n
from trader_diagnostics.cycle_audit where ativo='FOREX:EURUSD'
and diagnostics ? 'research' and diagnostics#>>'{research,forex_state}' is not null
group by 1 order by 2 desc;
select d.direction, a.diagnostics#>>array['research','forex_audit',d.direction,'state'] as first_block,count(*) n
from trader_diagnostics.cycle_audit a cross join (values ('CALL'),('PUT')) d(direction)
where a.ativo='FOREX:EURUSD' and a.diagnostics#>'{research,forex_audit}' is not null
group by 1,2 order by 1,3 desc;
