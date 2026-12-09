# TRADER AI PRO — segurança V28, critérios obrigatórios de lançamento
Revisão 2026-12-09. Estado: HOLD. Nenhuma alteração de produção ou contratação.
Este roteiro registra controles e critérios de aceitação, não uma certificação.

## Limites de confiança
- Navegador → painel e serviços → Supabase, IQ e Telegram: TLS verificado,
  destinos autorizados e credenciais distintas, mantidas somente no servidor.
- Telegram em grupo com bot não oferece E2EE; jamais enviar senhas, tokens,
  dados pessoais, saldos ou comprovantes individuais a esse canal.
- O motor precisa ler preços e indicadores em memória para processá-los.
  E2EE integral é incompatível com esse processamento convencional; cifrar
  exportações e campos sensíveis conforme necessidade, não prometer proteção
  absoluta. Dados de mercado e metadados ainda exigem controle de acesso.
- Senhas de usuários: usar autenticação gerenciada e hash com salt, nunca
  armazenamento reversível, senha própria em tabela ou hash simples.

## Requisitos para liberar (todos pendentes até evidência da revisão integrada)
1. Inventariar domínio, hospedagem, painel, banco, GitHub, bot, backups e
   integração IQ. Verificar identidade TLS, ausência de HTTP em produção,
   segredos separados, logs sem credenciais, tokens IQ somente leitura.
2. Confirmar 2FA e recuperação do proprietário em GitHub, Supabase e hospedagem.
   Revisar sessões, integrações, tokens antigos e revogar chaves expostas.
   Rotação coordenada com teste e rollback; não trocar segredos em produção
   às cegas. Nunca enviar chaves de recuperação por chat.
3. Implementar e testar autenticação do painel e autorização server-side
   por função/usuário, inclusive acesso direto à API, sessões expiradas,
   logout, MFA administrativo e limite de tentativas. Não confiar em
   controles visuais. Não criar mecanismo próprio de senhas.
4. Revisar RLS, grants, funções SECURITY DEFINER e três snapshots atualmente
   acessíveis ao público. As funções de resumo existentes têm search_path
   fixo e retornam agregados; restringi-las junto do novo painel autenticado,
   não interromper o painel atual. Testar acesso cruzado, anon, authenticated,
   perfil de pesquisa, serviço e admin. Importador privado sem login até
   provisão segura e teste efetivo; sem service_role no coletor.
5. Verificar criptografia em repouso de hospedagem/banco e ciclo de chaves.
   Backups privados, criptografia autenticada ou chave pública, chave de
   recuperação offline separada, retenção e teste de restauração isolada.
   Backup de 09/12 run 48208860414 concluído; não comprova restauração.
   Incluir schema, políticas, funções, dados de pesquisa e plano de auth,
   verificar cobertura real antes de anunciar recuperação integral.
6. Revisar permissões e visibilidade de repositórios e aplicações; migração
   do principal público para privado somente após testar acesso da hospedagem
   e plano gratuito. Privatização não apaga cópias públicas antigas.
   Escanear histórico por segredos, rotacionar qualquer credencial exposta.
7. Inventariar e auditar dependências, fixar versões revisadas e hashes,
   validar imagens e actions por digest/SHA; CI sem credenciais persistidas
   e com permissões mínimas. Scanner não prova ausência de vulnerabilidades.
8. Testar entradas malformadas, payloads excessivos, falhas de rede,
   redirecionamentos, repetição de eventos, limites, falha de autorização,
   indisponibilidade de dados e logs. Container sem root; validar recursos,
   isolamento, egress, atualização e monitoramento.
9. Manter trilha de auditoria e política de minimização, retenção e acesso.
   Separar pesquisa Digital, OTC, Forex e evidência de liquidação. Não usar
   dados divergentes/não verificados como rótulos de operações reais.
10. Bloquear alertas Digital por padrão e usar texto provisório para resultados
    não verificados; não anunciar GREEN/RED da corretora sem evidência.
    Confirmar melhoria prospectiva e conta demonstrativa, nunca ordens
    automáticas. Conferir release SHA, recuperação, único publicador,
    infraestrutura gratuita e autorização explícita antes de ativar.

## Mudanças de código em staging de 09/12
- Validação estrita de origem HTTPS no cliente Supabase e TwelveData.
- TwelveData: certificado verificado, redirecionamento bloqueado e erro remoto
  sanitizado; a restrição de host exige revisão se o endpoint mudar.
- Worker: códigos fixos para erros operacionais que poderiam vazar segredos.
- CI: contents: read e checkout sem persistência de credenciais.
- .gitignore: material de recuperação local; não substitui scanner do histórico.
- Contenção Digital e resultados neutros da V27.1 integrados ao código V28.
- Docker: permitir arquivo de dependências de backup no contexto restrito.
- Transporte MCP público permanece offline; não publicar segredo IQ nem
  confundir teste de regressão com conexão real.

## Sequência
Validar CI e controles acima; preparar ambiente privado isolado; verificar
compatibilidade de hospedagem e orçamento; realizar ensaio de segurança e
restauração; documentar evidências e bloqueios. Aplicar migrações com backup
validado; manter desligados novos alertas até revisão. Usar o roteiro
DEPLOYMENT_V28_RUNBOOK.md para interrupção e rollback. Nada de ativação
automática de negociação, mudança de plano ou migração destrutiva.
