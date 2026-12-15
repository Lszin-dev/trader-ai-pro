# Continuous Learning — proposta de estudo por sessão
Estado: desenvolvimento, não publicado. Nenhum sinal, operação ou promoção automática.

## Ciclo
- Observação e avaliação seguem as estratégias e calendários existentes.
- LEARNING_AFTER_DIGITAL_CLOSE=true é opção de implantação, inicialmente desligada.
- Quando habilitada, após fechamento Digital cadastrado, aguardar dez minutos
  e exigir pelo menos quinze minutos antes da próxima janela. Não tratar
  calendário desconhecido como fechamento. O corte de dados é fixo no fim
  da sessão mais dez minutos, não no momento em que o relatório for consultado.
- Quando desligada, preservar estudo quando ambos os mercados estiverem
  comprovadamente fechados pelo calendário, com corte diário anterior.
- No máximo uma tentativa por dia por processo, não deduplicação durável.
  Limite de 5000 registros e 90 dias, sem chamadas ao provedor de mercado.
  Monitorar RAM, CPU, duração do ciclo e heartbeat antes de habilitar.
  O relatório é armazenado pelo heartbeat existente, não é histórico de modelos.
- Excluir janelas sobrepostas cronologicamente por horizonte, bloquear ajuste
  quando a auditoria detectar inválidos, conflitos ou direções opostas.
  Separar M1/M5 e apresentar contagens por hora BRT, direção, faixa de score
  e consistência da tendência 5M. Tendência é proxy de regime, não classificador.
- Treino/validação cronológicos, mesmos pisos anteriores; resultados da
  TwelveData são referências de gráfico, não resultados oficiais IQ.
  Não calibrar probabilidades a partir de score técnico.

## Champion–Challenger
A versão vigente é referência congelada, não campeã comprovadamente lucrativa.
Famílias candidatas: reversão, continuidade, pullback, rompimento e regime.
Não criar filtros com base em resultados de um único dia. Congelar código,
parâmetros, fonte, ativo, horizonte, plano de amostragem e parada antes
da avaliação. Usar bloco A para hipóteses e bloco B independente para
confirmação. Comparar nas mesmas janelas com cobertura e abstinência,
margens, dependência temporal e liquidação demonstrativa. Relatório de
modelo atual usa maioria de treino como referência estatística, não
comparação com incumbente; não afirmar superioridade por essa métrica.
O protocolo de V28 continua separado no laboratório privado. HOLD.

## Replay e memória
backtest.py já permite replay local de CSV OHLC de 1 minuto, sem acesso
a mercado ou banco. Novos testes sintéticos verificam ausência de vela
futura na decisão e rejeição de expiração ausente. Ainda não há replay
executado sobre gráficos reais nesta revisão. Dados de sinais são
selecionados, não substituem histórico completo de mercado.
Preservar dados privados e backups autorizados, sem copiar cotações
para repositório público, ampliar permissões ou contornar restrições.
Importador V28 ainda incompatível com campos congelados mais recentes.
Não ativar coleta IQ contínua nem memória permanente sem resolver
contrato, segurança, recuperação e condições do fornecedor.

## Implantação
Confirmar CI; publicar somente branch revisada pelo operador, preservar
research-only, segredos e orçamento. Inicialmente manter opção de
estudo Digital desligada; verificar recursos em ambiente controlado
antes de ativar. Não modificar a produção nesta revisão.
