# Integridade dos resultados — IQ Option (03/12/2026)

Incidente relatado pelo usuário: duas observações recentes com resultados divergentes na IQ Option. Prints do grupo privado não acessíveis pelo conector; não há comprovação independente do resultado da corretora.

Candidatos à investigação (não confirmação dos prints):
- a11767fada7fe2b3043b: EUR/USD CALL 12:43 Brasília, M1 12:44, M5 12:48. Twelve Data: 1.08194 → 1.08193 / 1.08214.
- b7caa480a6b77f55aead: EUR/USD CALL 12:51 Brasília, M1 12:52, M5 12:56. Twelve Data: 1.08251 → 1.08258 / 1.08224.

O motor usa abertura de candles fechados nos horários de referência. Não usa strike, preço efetivo de execução ou preço de liquidação da corretora. Manter pesquisa e laboratório intactos; não alterar resultados retrospectivamente. Não calibrar usando dois exemplos.
V11: mensagens passam a indicar avaliação direcional da fonte e resultado IQ Option não verificado. Não publicar GREEN/RED da corretora sem evidência.

Próxima validação (#2): obter, por observação e expiração, ativo e modalidade (digital normal, não OTC), direção, horário previsto e efetivo da execução, vencimento efetivo, STR/valor de exercício, preço de liquidação e resultado exibido no histórico demo, identificador ou evidência da operação. Comparar com timestamps UTC e preços Twelve Data. Registrar divergências e separar a taxa de concordância da assertividade direcional. Não inferir liquidação por cor de vela, não substituir feed por outro sem comprovar correspondência, não usar conta real durante validação. Não há acesso autorizado confirmado à cotação de liquidação da IQ Option; a integração real permanece pendente.
