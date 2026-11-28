"""Read-only public dashboard aggregate RPCs. No direct historical table reads."""
from historico import obter_cliente

def obter_estatisticas_painel(expiracao, semanal=False, client=None):
    if expiracao not in (1,5):
        raise ValueError("Expiração inválida.")
    db = client if client is not None else obter_cliente()
    data = db.rpc("trader_historico_resumo", {"p_expiracao": expiracao, "p_semanal": bool(semanal)}).execute().data
    if not isinstance(data, dict) or not {"acertos","erros","empates","pendentes","total","taxa"} <= data.keys():
        raise RuntimeError("Resumo histórico inválido.")
    return data

def obter_pesquisa_painel(client=None):
    db = client if client is not None else obter_cliente()
    data = db.rpc("trader_pesquisa_resumo", {}).execute().data
    if not isinstance(data, dict) or not {"1","5"} <= data.keys():
        raise RuntimeError("Resumo de pesquisa inválido.")
    return {int(k): data[k] for k in ("1","5")}
