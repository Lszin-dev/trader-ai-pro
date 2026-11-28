# Alertas de pesquisa simulada

O bot envia apenas novas observações de pesquisa persistidas (duas expirações novas), não ordens. A deduplicação usa as chaves únicas de pesquisa. Não há repetição automática após falha ambígua; uma notificação pode ser perdida. O monitor continua em caso de falha.

Variáveis privadas do worker: TELEGRAM_ALERTS_ENABLED=true, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (ID de conversa privada positivo). O bot precisa receber /start do usuário antes do envio. Não coloque token em GitHub ou Streamlit. Para testar no shell privado do worker: python telegram_alerts.py. Não envie credenciais em prints.

O painel destaca a última observação recente e oferece som opcional (autoplay depende das permissões do navegador). Não há garantia de entrega nem de atualização instantânea. Não usa créditos adicionais da Twelve Data.
