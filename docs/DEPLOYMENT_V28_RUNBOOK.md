# TRADER AI PRO — V28: implantação condicionada e recuperação
Data da revisão: 2026-12-08 (UTC). Estado: NÃO AUTORIZADA PARA PRODUÇÃO.
Este roteiro não executa deploy, não altera a base, não contrata serviço e não
habilita negociação. A V28 permanece um protótipo offline com fixtures.

## 1. Revisões de referência (não confundir branch com imagem efetivamente implantada)

| Componente | Revisão verificada no GitHub | Evidência |
|---|---|---|
| V27 de referência | 117cdce53e5715a57c077a62736aa36c1cdd1a3e | branch development/iq-compatibility-v27 |
| V27.1 contenção de alertas e pesquisa | c6074d73c0abecdba97621119aeb76fd54de385f | https://github.com/Lszin-dev/trader-ai-pro/actions/runs/48075857453 (199 testes) |
| V28 offline | 870e2e8de048162a38ac9f49d72c6eb32be2904e | https://github.com/Lszin-dev/trader-ai-pro/actions/runs/47941105486 (276 testes) |
| Laboratório privado, auditoria integrada | 21d65420ac7e26a2d619aa88faf4a05368d3d779 | https://github.com/Lszin-dev/trader-ai-pro-iq-lab/actions/runs/48110670220 (70 testes) |

As contagens se referem a suítes distintas; V27.1 e V28 compartilham testes.
Nenhum desses resultados demonstra assertividade real. O estado da implantação
Northflank não foi inspecionado nesta revisão. As branches V27.1 e V28 divergiram:
não substituir uma pela outra sem integrar e testar as correções de contenção.

## 2. Bloqueios atuais (não promover enquanto houver pendência)

- [ ] Confirmar a imagem/commit realmente executado pelo serviço Northflank.
- [ ] Validar a contenção V27.1 em ambiente isolado; aprovar a mudança separadamente.
- [ ] Integrar as correções V27.1 à futura revisão V28, preservando a contenção.
- [ ] Implementar e validar transporte MCP de leitura no laboratório privado.
- [ ] Confirmar contratos reais de resposta, candles fechados, frescor, UTC,
      sessão Digital ao vivo, identificadores regulares/OTC e limite compartilhado.
- [ ] Confirmar com suporte o acesso exclusivo ao histórico Digital demonstrativo.
      Forex aceita balance_id; Digital não aceita esse filtro no schema observado.
- [ ] Validar resultados demonstrativos, horários, instrumento e preço de abertura/
      encerramento; divergências ficam separadas da estatística original.
- [ ] Ensaiar recuperação do backup recente em ambiente isolado.
- [ ] Verificar recursos, limites, política de dados e custos antes de operação contínua.
- [ ] Comprovar melhoria prospectiva por ativo/direção/prazo, com cobertura,
      dados inconclusivos e incerteza. Meta 80% não é promessa de resultado.
- [ ] Revisão humana explícita antes de qualquer publicação de sinais.

O Dockerfile atual inicia python worker.py com DATA_PROVIDER=twelvedata.
O OfflineMCPClient aceita apenas ScriptedTransport; publicar a branch V28
com esse Dockerfile NÃO significa ativar o MCP. Não usar a imagem atual
como motor MCP nem colocar o token IQ no repositório público.

## 3. Sequência de implantação futura (somente após os bloqueios correspondentes)

A. Preparação: identificar commit, digest da imagem, configuração privada e
   versão de sessão de mercado da implantação em execução. Guardar referências
   de recuperação sem exportar segredos. Conferir calendário vigente.
B. Contenção: executar testes da V27.1 e validar o comportamento com
   DIGITAL_RESEARCH_ONLY=true (sem novos alertas Digital; pesquisa e resultados
   anteriores preservados). Verificar efeitos no painel e mensagens pendentes.
   Não presumir que a versão já foi implantada.
C. Laboratório MCP: executar leitura finita, sem permissão de ordens,
   sem saldo real e sem histórico Digital não filtrado. Validar a forma real da
   resposta; aplicar orçamento conservador compartilhado e pausa em erros.
D. Observação paralela: se houver capacidade gratuita e autorização, usar
   ambiente privado separado, sem credenciais de escrita na base de produção,
   sem bot do grupo, sem ordens, sem substituição do worker. Não criar recursos
   pagos. Dados do laboratório ficam segregados e com proveniência.
E. Revisão: comparar os dados com amostras demonstrativas e avaliar estratégias
   com janelas futuras congeladas; medir cobertura e divergência nos dois sentidos.
   Sem evidência suficiente, continuar em observação.
F. Somente depois de aprovação explícita, preparar uma revisão integrada
   identificada por SHA e imagem imutável. Testar em CI, revisar migrações
   separadamente e ensaiar retorno. Manter apenas um publicador ativo.
   Inicializar sem novos alertas; observar heartbeat, sessões, frescor,
   quota, erros, memória e resultados pendentes. Nenhuma ordem automática.

## 4. Critérios de interrupção

Interromper publicação e não reutilizar dados antigos se: fonte inesperada,
mercado não confirmado aberto, candle ausente/atrasado, perda de sessão,
limite de leitura, divergência de ativo/expiração, inconsistência de resultado,
falha de persistência ou entrega, segredo exposto, reinícios repetidos ou
ausência do heartbeat esperado. Limiar operacional futuro deve ser definido
com dados de observação; não inventar SLA.

## 5. Recuperação (rollback de código, não de dados)

1. Suspender a publicação e parar a instância candidata antes de qualquer
   reinício da versão anterior. Evitar publicadores concorrentes.
2. Preservar logs sanitizados, SHA, digest da imagem e horário da falha.
   Não apagar registros de pesquisa, avaliações ou recibos do Telegram.
3. Restaurar a última imagem efetivamente verificada e sua configuração
   previamente registrada. Preferir a revisão de contenção V27.1 somente
   depois de testada e implantada com sucesso; V27 antiga não tem o
   interruptor DIGITAL_RESEARCH_ONLY. Se retornar à V27 antiga, não permitir
   a retomada de novos alertas até revisão da configuração.
4. Conferir versão, heartbeat, fonte, sessão de mercado, pendências e
   ausência de duplicidade. Não religar alertas automaticamente.
5. Separar falha de código de perda de dados. Rollback de código não requer
   restaurar backup sobre a base em produção. Nunca sobrescrever a base
   atual para recuperar uma versão de código.
6. Se houver perda de dados, suspender gravações, preservar evidências,
   verificar cópia cifrada e restaurar primeiro em ambiente separado.
   Validar contagens, chaves, consistência e permissões antes de decidir
   uma recuperação seletiva. Não executar restauração destrutiva sem revisão.

## 6. Evidência de backup

Execução privada de 08/12/2026, 01:55 UTC:
https://github.com/Lszin-dev/trader-ai-pro-backups/actions/runs/47966542350
Concluída com sucesso; artifact ZIP de 62.899 bytes confirmado nos logs.
Isso confirma upload do artifact, não a integridade de uma restauração.
O export lógico não substitui backup transacional completo do PostgreSQL.
Não registrar a chave de recuperação nem segredos em tickets, docs ou logs.
A restauração dessa cópia ainda não foi ensaiada nesta revisão.

## 7. Decisão atual

HOLD — manter V28 fora de produção. Preparar próximo teste privado finito
de adaptação dos candles reais ao contrato do protótipo. Não consultar
histórico Digital sem resolver o isolamento da conta demo. Não executar
ordens, migrar dados, criar serviços ou alterar produção a partir deste roteiro.
