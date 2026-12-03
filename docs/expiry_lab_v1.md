# Laboratório de expirações v1 — protocolo congelado em 03/12/2026

Pesquisa prospectiva em demo. Não gera alertas, não cria ordens e não altera o histórico oficial.
A unidade é a mesma oportunidade oficial confirmada pelo provedor, por ativo/direção/horário/expiração.
Cada oportunidade elegível para coleta registra M1 e M5, inclusive rejeições do filtro, em public.laboratorio_horizontes_v1.
A decisão eligible é tomada antes da entrada, com dados fechados. Não há ajuste retrospectivo.
M1: EMA, MACD, preço em relação à EMA, RSI, momentum e direção da vela de 1M.
M5: consistência/tendência de 5M, EMA, MACD, preço, momentum 1M; três candles 5M alinhados e distância EMA/ATR >= 0,30.
São hipóteses iniciais, não probabilidades; não foram escolhidas por maximizar o resultado dos dias 01 e 02.
O laboratório não busca novos candidatos independentes nesta fase; testa filtros em uma amostra pareada com o motor atual.
Só registra antes do horário de entrada, com pelo menos 10 segundos de antecedência, evento <= 30 s e candle fechado recente; pode perder oportunidades por latência ou reinício. Registra ambas as expirações mesmo se rejeitadas, para comparar cobertura e eficácia.
A avaliação reutiliza os candles oficiais já coletados, sem novas requisições à Twelve Data; até 40 pendências por ciclo.
O processamento ocorre após os alertas oficiais, com tratamento de exceções. LAB_HORIZONS_ENABLED=false desabilita o laboratório.
Para comparar: por versão/expiração e eligible, contar ACERTO, ERRO, EMPATE, PENDENTE, SEM_DADOS, cobertura, tamanho de amostra e oportunidades distintas. Separar dados usados para desenvolvimento dos testes prospectivos seguintes; não promover filtros apenas por resultados de poucos dias.
Não há compatibilidade comprovada com IQ Option ou rentabilidade. Nenhuma mudança automática em parâmetros de produção.
