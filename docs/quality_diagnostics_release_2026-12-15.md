# Diagnósticos de qualidade — candidato de atualização da V27.1

Estado: branch isolada, não publicada. Base: development/calendar-health-v27-1,
commit 91b95d6922c993553162ec0b529b66b9265762c4.
Escopo: observabilidade do laboratório. Nenhuma mudança de direção, score,
expiração, orçamento, estratégia, regra de publicação ou credencial.

## Alterações
- Motivos explícitos de indisponibilidade de quality-hypotheses-v1.
- Medição descritiva de margem em pips e diferenças REST/WS na avaliação
  experimental, sem reclassificar resultado. Mantém dados originais.
- Relatório SQL de leitura separado por versão, prazo, direção e dia BRT.
- Testes unitários e teste da gravação em cliente simulado.
- Dados anteriores sem diagnóstico permanecem como legacy_or_missing.

## Condições antes de publicação
1. Confirmar suíte completa da branch e revisar diff.
2. Conferir na hospedagem a branch ativa, configuração research-only e
   ausência de mudança em segredos, orçamento ou permissões.
3. Publicar somente a atualização de diagnóstico, mantendo Digital em
   pesquisa e sem mudar filtros. Não iniciar coleta IQ recorrente.
4. Verificar build e estado do serviço; checar heartbeat, orçamento,
   calendário e erros. Após novas amostras naturais, verificar os códigos
   de indisponibilidade e price_sensitivity_v1. Não gerar sinais de teste
   ou resultados artificiais na produção.
5. Em caso de regressão, voltar à revisão base acima. Não apagar histórico.

Não confundir 0,5/1 pip com limiar de exclusão, score com probabilidade,
ou preços REST/WS com liquidação IQ. Não selecionar filtros com base no
resultado de um dia. O laboratório independente já existe e deve ser
avaliado separadamente das versões pareadas.

Memória permanente V28 e uso comercial permanecem fora do escopo:
contrato de persistência, segurança, termos de uso, proveniência e
liquidação ainda pendentes. Não afrouxar importador nem contornar bloqueios.
