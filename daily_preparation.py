"""Non-cycling daily preparation text. Exact-body uniqueness, not semantic novelty."""
from datetime import date

EPOCH = date(2026,12,3)
PARTS = [
    [
        "Nesta nova sessão",
        "No início de hoje",
        "Na preparação de hoje",
        "Antes de observar o mercado",
        "Ao começar a pesquisa",
        "Para a sessão de hoje",
        "Neste novo dia de estudo",
        "Antes da próxima análise",
        "No planejamento desta sessão",
        "Ao retomar o monitoramento",
        "Neste momento de preparação",
        "Na abertura prevista de hoje",
        "Para começar com clareza",
        "Ao iniciar mais um estudo",
        "Antes de uma nova sessão",
        "No nosso exercício de hoje"
    ],
    [
        "priorize a qualidade dos dados",
        "valorize o método acima do resultado isolado",
        "mantenha a atenção nos critérios",
        "considere a incerteza de cada previsão",
        "respeite os limites da análise",
        "observe antes de concluir",
        "dê espaço para a paciência",
        "coloque a transparência em primeiro lugar",
        "prefira clareza a quantidade",
        "reconheça que os resultados variam",
        "avalie as evidências com calma",
        "trate os erros como informação",
        "preserve a disciplina do processo",
        "mantenha expectativas realistas",
        "lembre-se de que aguardar é válido",
        "concentre-se no aprendizado"
    ],
    [
        "Registre as observações",
        "Compare os resultados",
        "Revise as informações disponíveis",
        "Observe o comportamento dos preços",
        "Avalie as condições do estudo",
        "Examine os dados com cuidado",
        "Mantenha o registro atualizado",
        "Anote as divergências",
        "Acompanhe as confirmações",
        "Respeite os períodos de pausa",
        "Considere os resultados anteriores",
        "Leia os indicadores com atenção",
        "Confira os horários",
        "Avalie também os erros",
        "Organize as evidências",
        "Revise os critérios de pesquisa"
    ],
    [
        "sem antecipar conclusões",
        "sem necessidade de realizar operações",
        "com atenção às limitações dos dados",
        "sem transformar uma previsão em certeza",
        "com paciência e objetividade",
        "sem pressa para obter resultados",
        "com foco no ambiente demonstrativo",
        "sem confundir simulação com execução",
        "com a mesma atenção aos acertos e erros",
        "sem ignorar as diferenças de cotação",
        "com respeito aos limites do método",
        "sem depender de uma única observação",
        "sem promessas de rentabilidade",
        "com atenção à qualidade das evidências",
        "sem deixar que a expectativa dite decisões",
        "com serenidade e transparência"
    ]
]
CAPACITY = 16**4

def preparation_body(day):
    offset=(day-EPOCH).days
    if not 0<=offset<CAPACITY:
        return None  # No repeat when the repertoire is exhausted.
    # Odd multiplier permutes the 16**4 possible combinations, without cycling
    # through the domain twice. No randomness or process-local state.
    n=(offset*21845+19037)%CAPACITY
    choices=[]
    for bank in PARTS:
        choices.append(bank[n%16])
        n//=16
    a,b,c,d=choices
    return f"{a}, {b}. {c} {d}."
