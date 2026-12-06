"""Read-only Dual Mode dashboard. Only aggregated research data; no broker execution."""
from collections import Counter
import math
import pandas as pd
import streamlit as st
from historico import obter_cliente

VERSION="V21"
PERIODS={"Hoje":"today","Esta semana":"week","Histórico geral":"all"}
NAMES={"ACERTO":"GREEN","ERRO":"RED","EMPATE":"Empate","PENDENTE":"Pendente","SEM_DADOS":"Sem dados","DIVERGENTE":"Divergente"}
BUCKETS={"PASS":"Aprovado","FAIL":"Rejeitado","UNKNOWN":"Não medido","AGREE":"Coincidente","DISAGREE":"Divergente"}

def brt(value):
    try:
        return pd.Timestamp(value).tz_convert("America/Sao_Paulo").strftime("%d/%m/%Y %H:%M:%S")
    except (ValueError,TypeError,AttributeError):
        return "—"

def session_gate(row,worker,now=None,model="digital"):
    """Fail closed on missing/stale schedule. Do not infer Digital from spot Forex."""
    now=pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    d=row.get("detalhes") or {}
    wd=worker.get("detalhes") or {}
    field="forex_session" if model=="forex" else "digital_session"
    allowed_field="forex_signals_allowed" if model=="forex" else "new_signals_allowed"
    session=d.get(field) or wd.get(field) or {}
    if not isinstance(session,dict):
        session={}
    try:
        ages=[(now-pd.Timestamp(r["atualizado_em"])).total_seconds() for r in (row,worker)]
        fresh=all(-5<=a<=300 for a in ages)
        status_ok=row.get("status")=="observed" and worker.get("status") in ("observed","running")
        allowed=(fresh and status_ok and d.get(allowed_field) is True
                 and session.get("state")=="scheduled_open" and session.get("open") is True
                 and pd.Timestamp(session["start"])<=now
                 and now.floor("min")+pd.Timedelta(minutes=6)<pd.Timestamp(session["end"]))
    except (KeyError,ValueError,TypeError,AttributeError):
        allowed=False
    return allowed,session

def count_status(rows):
    c=Counter()
    for r in rows:
        c[r["status"]]+=int(r["n"])
    return c

def rate(c):
    n=c["ACERTO"]+c["ERRO"]
    return 100*c["ACERTO"]/n if n else None

def rate_text(c):
    value=rate(c)
    return f"{value:.2f}%" if value is not None else "Sem amostra"

@st.cache_data(ttl=20,show_spinner=False)
def read_dual():
    r=obter_cliente().table("trader_dual_snapshot_v1").select("report,updated_at").eq("id",True).limit(1).execute().data
    if not r or not isinstance(r[0].get("report"),dict):
        raise RuntimeError("Resumo ainda não publicado.")
    return r[0]

def get_report():
    try:
        r=read_dual()
        now=pd.Timestamp.now(tz="UTC")
        age=(now-pd.Timestamp(r["updated_at"])).total_seconds()
        st.caption("Resumo do banco: "+brt(r["updated_at"])+" BRT · "+VERSION)
        if not -5<=age<=360 or str(r["report"].get("day"))!=str(now.tz_convert("America/Sao_Paulo").date()):
            st.warning("Resumo desatualizado. Os números são históricos, não representam o estado atual.")
        return r["report"]
    except Exception:
        st.warning("Resumo indisponível. Nenhuma ausência de dados deve ser interpretada como zero resultados.")
        return None

def period(key):
    return PERIODS[st.radio("Período",list(PERIODS),horizontal=True,key=key)]

def period_rows(report,name,p):
    return [r for r in report.get(name,[]) if r.get("period")==p]

def metrics(rows):
    c=count_status(rows)
    a,b=st.columns(2)
    a.metric("Assertividade simulada",rate_text(c))
    b.metric("Avaliações",sum(c.values()))
    a,b=st.columns(2)
    a.metric("🟢 GREEN",c["ACERTO"]); b.metric("🔴 RED",c["ERRO"])
    st.caption(f"Empates: {c['EMPATE']} · Pendentes: {c['PENDENTE']} · Sem dados: {c['SEM_DADOS']} · Divergentes: {c['DIVERGENTE']}")
    if c["ACERTO"]+c["ERRO"]:
        st.progress(c["ACERTO"]/(c["ACERTO"]+c["ERRO"]))
    else:
        st.info("Ainda não existem decisões concluídas neste período.")
    return c

def table_groups(rows,fields,labels,forex=False):
    groups={}
    for r in rows:
        k=tuple(r.get(field) for field in fields)
        groups.setdefault(k,[]).append(r)
    out=[]
    for k,items in sorted(groups.items(),key=lambda x:tuple(str(v) for v in x[0])):
        c=count_status(items)
        row=dict(zip(labels,k))
        row.update({"GREEN":c["ACERTO"],"RED":c["ERRO"],"Empates":c["EMPATE"],
                    "Pendentes":c["PENDENTE"],"Sem dados":c["SEM_DADOS"],"Divergentes":c["DIVERGENTE"],
                    "Taxa":rate_text(c)})
        if forex:
            values=[float(i["net_pips"]) for i in items if i.get("net_pips") is not None]
            row["Pips após spread"]=round(sum(values),2) if values else None
        out.append(row)
    if out:
        st.dataframe(pd.DataFrame(out),hide_index=True,use_container_width=True)
    else:
        st.info("Sem registros para este filtro.")

def daily_history(report,model):
    rows=report.get(model+"_daily",[])
    if not rows:
        st.info("Sem histórico diário neste modelo.")
        return
    out=[]
    for day in sorted({r["day"] for r in rows},reverse=True):
        items=[r for r in rows if r["day"]==day]
        c=count_status(items)
        row={"Dia (BRT)":day,"GREEN":c["ACERTO"],"RED":c["ERRO"],"Empate":c["EMPATE"],
             "Pendente":c["PENDENTE"],"Sem dados":c["SEM_DADOS"],"Divergente":c["DIVERGENTE"],"Taxa":rate_text(c)}
        if model=="forex":
            values=[float(r["net_pips"]) for r in items if r.get("net_pips") is not None]
            row["Pips após spread"]=round(sum(values),2) if values else None
        out.append(row)
    df=pd.DataFrame(out)
    st.bar_chart(df.set_index("Dia (BRT)")[["GREEN","RED"]].sort_index(),color=["#22c55e","#ef4444"])
    st.dataframe(df,hide_index=True,use_container_width=True)
    st.caption("Últimos 30 dias corridos com registros; dias sem observações não são inventados.")

@st.fragment(run_every="30s")
def dual_performance(model,advanced):
    st.subheader("Desempenho • "+("Digital" if model=="digital" else "Forex"))
    st.caption("Twelve Data · simulação · não é resultado confirmado na corretora.")
    report=get_report()
    if report is None: return
    p=period("dual_period_"+model)
    rows=period_rows(report,model,p)
    metrics(rows)
    if model=="forex":
        values=[float(r["net_pips"]) for r in rows if r.get("net_pips") is not None]
        st.metric("Pips após spread hipotético",f"{sum(values):+.2f}" if values else "Sem amostra")
        st.caption("Spread de referência: 0,7 pip; sem slippage, demais custos ou preços BID/ASK da corretora. Saída retrospectiva em candles completos.")
        table_groups(rows,["side"],["Direção"],True)
    else:
        st.caption("Deduplicação por ativo, direção, entrada e expiração. Taxa exclui empate, pendente, sem dados e divergência.")
        table_groups(rows,["direction","expiry"],["Direção","Minutos"])
    st.subheader("Histórico diário")
    daily_history(report,model)

@st.fragment(run_every="30s")
def laboratories(advanced):
    st.subheader("Laboratórios • Digital")
    st.caption("Hipóteses em paralelo; nenhuma substitui a estratégia oficial. Resultados REST simulados.")
    report=get_report()
    if report is None: return
    p=period("lab_period")
    f=st.selectbox("Experimento",["Horizonte","Horizonte independente","Reversão","Extensão","WS x REST"],key="lab_filter")
    rows=[dict(r,bucket=BUCKETS.get(r["bucket"],r["bucket"])) for r in period_rows(report,"labs",p) if r["filter"]==f]
    if f=="WS x REST":
        c=Counter()
        for r in rows: c[r["bucket"]]+=int(r["n"])
        a,b=st.columns(2)
        a.metric("Coincidentes",c["Coincidente"]); b.metric("Divergentes",c["Divergente"])
        st.caption(f"Não medidos: {c['Não medido']}. Concordância entre transportes da mesma fonte, não com a IQ Option.")
    elif f=="Horizonte independente":
        st.caption("Candidatos elegíveis registrados prospectivamente sem depender do alerta oficial. Não há grupo rejeitado nem evidência de execução na corretora.")
    else:
        st.caption("Compare aprovados e rejeitados separadamente; não medido inclui registros anteriores à implantação.")
    table_groups(rows,["direction","expiry","bucket"],["Direção","Minutos","Grupo"])
    st.caption("A mesma oportunidade pode aparecer em vários experimentos e expirações. Não some os laboratórios como amostras independentes.")

@st.fragment(run_every="30s")
def reliability_panel():
    st.subheader("Confiabilidade e auditoria")
    report=get_report()
    if report is None: return
    b=report.get("broker") or {}
    st.markdown("**IQ Option — comparações documentadas**")
    a,c=st.columns(2)
    a.metric("Comparações",b.get("compared","—"))
    c.metric("Coincidentes",b.get("agree","—"))
    a,c=st.columns(2)
    a.metric("Divergências",b.get("disagree","—"))
    c.metric("Maior diferença final (pip)",b.get("max_close_error_pips","—"))
    st.caption("Somente evidências fornecidas e revisadas; não há feed autenticado da corretora. Amostra selecionada, não taxa real de assertividade.")
    st.caption(f"Base Digital: {report.get('digital_total','—')} avaliações únicas; evidências não implicam cobertura de operações da corretora.")
    p=period("audit_period")
    audit=next(iter(period_rows(report,"audit",p)),{})
    st.markdown("**Infraestrutura e consistência Twelve Data**")
    a,c=st.columns(2)
    a.metric("Ciclos auditados",audit.get("cycles","—"))
    c.metric("Ciclos com erro",audit.get("errors","—"))
    a,c=st.columns(2)
    a.metric("Janelas de comparação",audit.get("quote_audits","—"))
    c.metric("Diferença máxima WS x REST (pip)",audit.get("max_open_pips","—"))
    st.caption("Janelas sobrepostas; não são ticks independentes. Uma discrepância não identifica, por si só, a causa ou o preço de liquidação.")

@st.fragment(run_every="30s")
def telegram_panel():
    st.subheader("Telegram • auditoria de entregas")
    report=get_report()
    if report is None: return
    p=period("tg_period")
    rows=period_rows(report,"telegram",p)
    c=Counter()
    for r in rows: c[r["state"]]+=int(r["n"])
    a,b=st.columns(2)
    a.metric("Aceitas pela API",c["sent"]); b.metric("Não confirmadas",c["unconfirmed"])
    st.caption(f"Tentativas sem confirmação final: {c['attempted']}. Aceite não comprova leitura no telefone.")
    if rows:
        items=[]
        for category in sorted({r["category"] for r in rows}):
            v=Counter()
            for r in rows:
                if r["category"]==category: v[r["state"]]+=int(r["n"])
            items.append({"Tipo":category,"Aceitas":v["sent"],"Incerta":v["unconfirmed"],"Tentativa":v["attempted"]})
        st.dataframe(pd.DataFrame(items),hide_index=True,use_container_width=True)
    else:
        st.info("Nenhum comprovante registrado neste período.")
    st.caption("Histórico agregado de entregas. Pré-alertas/cancelamentos antigos sem registro persistente não são contabilizados. Não há leitura direta do grupo.")

def forex_monitor(rows,chart_callback,advanced):
    st.subheader("Forex • COMPRA / VENDA")
    st.caption("Modelo experimental independente · sem ordens automáticas · saídas retrospectivas.")
    row=next((r for r in rows if r.get("ativo")=="FOREX:EURUSD" and r.get("provider")=="twelvedata"),{})
    worker=next((r for r in rows if r.get("ativo")=="_WORKER" and r.get("provider")=="twelvedata"),{})
    allowed,session=session_gate(row,worker,model="forex")
    a,b=st.columns(2)
    a.metric("Novas observações","Permitidas na agenda" if allowed else "Pausadas / não confirmadas")
    b.metric("Spread de estudo","0,7 pip")
    st.info("Saídas em avaliação por objetivo, limite ou tempo máximo de 5 minutos. Preços executáveis da IQ Option não disponíveis.")
    if session.get("start") and session.get("end"):
        st.caption("Janela cadastrada: "+brt(session["start"])+" → "+brt(session["end"])+" BRT.")
    if not allowed: st.caption(session.get("reason","Estado da agenda indisponível."))
    st.caption("Abertura da corretora não verificada ao vivo.")
    chart_callback(row,advanced)

@st.fragment(run_every="60s")
def learning_panel():
    st.subheader("IA • Laboratório de aprendizado")
    st.caption("Pesquisa retrospectiva independente M1/M5 · sem sinais automáticos · sem validação IQ Option.")
    try:
        rows=obter_cliente().table("monitoramento_estado").select("detalhes,atualizado_em").eq("provider","twelvedata").eq("ativo","_WORKER").limit(1).execute().data
        report=(rows[0].get("detalhes") or {}).get("learning_lab") or {}
    except Exception:
        report={}
    if report.get("state")!="observed":
        st.info("Relatório de aprendizado ainda indisponível. Nenhum modelo foi liberado.")
        return
    st.caption("Dados até "+brt(report.get("cutoff"))+" BRT · janela de até 90 dias")
    audit=report.get("audit") or {}
    a,b=st.columns(2)
    a.metric("Registros brutos",audit.get("raw_rows","—"))
    b.metric("Avaliações utilizáveis",audit.get("usable","—"))
    st.caption("Duplicatas por perfil, empates, conflitos e dados incompletos não são exemplos de treino.")
    for expiry in ("1","5"):
        d=(report.get("horizons") or {}).get(expiry,{})
        st.markdown("**M"+expiry+" — pesquisa**")
        a,b,c=st.columns(3)
        a.metric("Treino",d.get("train_n",0))
        b.metric("Teste posterior",d.get("test_n",0))
        c.metric("Dias",d.get("days",0))
        if d.get("state")!="retrospective_only":
            st.info("Amostra insuficiente: mínimo 100 treino, 50 teste, 5 dias de treino e 2 dias de teste, com ambas as classes no treino.")
        else:
            a,b=st.columns(2)
            a.metric("Acurácia retrospectiva",f"{100*d['model_accuracy']:.1f}%")
            b.metric("Referência classe majoritária",f"{100*d['baseline_accuracy']:.1f}%")
            st.caption(f"Brier modelo: {d['model_brier']:.4f} · referência: {d['baseline_brier']:.4f} (menor é melhor).")
    st.warning("Não é previsão de acerto na corretora. Testes retrospectivos repetidos não são validação prospectiva. Nenhuma promoção automática.")
