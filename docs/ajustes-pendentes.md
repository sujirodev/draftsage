# Ajustes pendentes (caixa de entrada)

O backlog estruturado fica em [`docs/backlog/`](backlog/README.md): um arquivo por item
(`AJ-nn.md`) com evidencia, criterios de aceite, teste que prova e ordem de execucao em lotes.

Este arquivo e so para anotacoes rapidas durante o uso real. Na triagem, cada anotacao vira um
item em `docs/backlog/` com o proximo id livre (o ultimo usado e AJ-24; ids nunca sao
renumerados) e sai daqui. Se um cenario real reproduz o problema, o item ganha um teste
`xfail(strict=True, reason="AJ-nn: ...")` em `daemon/tests/integration/test_replay_cenarios.py`.

Formato sugerido: data e hora UTC, partida ou cenario, o que aconteceu, o que era esperado.

## Anotacoes

- 2026-12-22 20:06:18Z, Arena (fila 1750): daemon logou nivel error "Exception in callback _ProactorBasePipeTransport._call_connection_lost()" com ConnectionResetError WinError 10054 (socket fechado pelo outro lado). Inofensivo (ruido do asyncio Proactor no Windows), mas deve ser tratado no exception handler do loop (ignorar/registrar como debug ConnectionResetError em _call_connection_lost) para nao poluir o log de erros.
- 2026-12-22, auto-accept: atraso real fica 0,25 a 0,5 s acima do sorteado (processamento). Descontar a latencia media do sorteio para cair na faixa configurada.
