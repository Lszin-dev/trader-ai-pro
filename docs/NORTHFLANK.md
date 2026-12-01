# Northflank — worker de monitoramento

Selecione serviço Combined, branch development/automation-ai-foundation, Dockerfile do repositório, contexto / e caminho /Dockerfile. O CMD padrão já inicia python worker.py. O serviço não precisa de porta pública, domínio nem health check HTTP. Use uma única instância e o plano gratuito exibido no painel.

Variáveis de runtime (não de build):

- DATA_PROVIDER=twelvedata
- TWELVE_DATA_SYMBOLS=EUR/USD
- SCAN_INTERVAL_SECONDS=120
- DAILY_CREDIT_BUDGET=750
- MIN_CANDIDATE_CONFIRMATIONS=2
- REVALIDATION_COOLDOWN_SECONDS=600
- USAGE_CHECK_INTERVAL_SECONDS=900
- RESEARCH_ENABLED=true somente após migração e validação das permissões
- SUPABASE_URL, SUPABASE_KEY (credencial de escrita), TWELVE_DATA_API_KEY: segredos de runtime, nunca no GitHub ou no Dockerfile.

Após deploy, confira os logs e as linhas _WORKER e FOREX:EURUSD na tabela monitoramento_estado. No sábado, espera-se mercado fechado e heartbeat sem consumo da Twelve Data. Em mercado aberto, confira a atualização do candle e a resposta do provedor. O Streamlit deve usar a mesma base e a branch atualizada. Nenhum deploy ou cobrança foi realizado pelo commit.

A imagem do worker não instala Streamlit. A interface continua em hospedagem separada; o import de Yahoo Finance é adiado até uso efetivo. O plano gratuito de 256 MB precisa de teste real de memória.

## Alertas Telegram — configuração privada

Crie um bot dedicado pelo @BotFather e adicione-o ao grupo privado. No iPhone, permita notificações e sons do Telegram e do grupo. Configure somente segredos de runtime da Northflank, nunca no GitHub: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (ID numérico negativo do grupo) e TELEGRAM_ALERTS_ENABLED=true.

Para descobrir o ID sem compartilhar o token, deixe TELEGRAM_CHAT_ID vazio, configure TELEGRAM_SETUP_CODE com um código aleatório exclusivo de pelo menos 12 caracteres, e envie /vincular@nome_do_bot seguido desse código no grupo. O motor registra apenas o ID encontrado nos logs. Copie o ID para TELEGRAM_CHAT_ID e remova TELEGRAM_SETUP_CODE. Não há vínculo automático nem envio a grupos não configurados. Se necessário use um bot novo, dedicado, sem webhook. A descoberta não apaga atualizações.

Opcional: TELEGRAM_TEST_ON_START=true envia um único teste por inicialização do processo; remova após verificar. Alertas de pesquisa são emitidos apenas após registro novo, agrupados por ativo, direção e horário; nenhuma repetição retroativa. Telegram aceito pela API não comprova que o iPhone tocou. Nenhum serviço pago é exigido.
