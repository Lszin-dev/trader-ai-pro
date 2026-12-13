import json
import math
import io
import wave
import struct

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from data_feed import get_market_data
from panel_stats import obter_estatisticas_painel, obter_pesquisa_painel
from indicators import calculate_indicators
from monitor_state import listar_estado_monitoramento
from strategy import analyze_market
from reliability import quote_is_current
from research import STRATEGY_VERSION
from dual_dashboard import (session_gate, dual_performance, laboratories, reliability_panel,
                            telegram_panel, forex_monitor, learning_panel)

st.set_page_config(page_title="TRADER AI PRO", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""
<style>
[data-testid="stMainBlockContainer"], .block-container {
    max-width: 1320px;
    padding-bottom: 3rem;
}
[data-testid="stMetric"] {background:#111c2d; border:1px solid #26364a; padding: .85rem; border-radius:12px; height:100%;}
[data-testid="stMetricValue"] {font-size:clamp(1rem,2vw,1.65rem);}
[data-testid="stMetricLabel"] {color:#a6b6ca;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:14px;}
@media(max-width:760px) {
    [data-testid="stMainBlockContainer"], .block-container {
        padding-left:.8rem; padding-right:.8rem; padding-bottom:2rem;
    }
    [data-testid="stMetric"] {padding:.65rem;}
    [data-testid="stMetricValue"] {font-size:1.2rem;}
}
</style>
""", unsafe_allow_html=True)

# Keep the native Streamlit top inset and use a separate native header block.
with st.container(border=True):
    st.markdown(":green[**DUAL MODE / MARKET INTELLIGENCE**] · V27")
    st.title("TRADER AI PRO", anchor=False)
    st.caption("Monitoramento na nuvem · Análise técnica · Pesquisa simulada")


def num(value, digits=2, suffix=""):
    try:
        n=float(value)
        return f"{n:.{digits}f}{suffix}" if math.isfinite(n) else "—"
    except (ValueError,TypeError):
        return "—"

def stamp(value, short=False):
    try:
        t=pd.to_datetime(value,utc=True,errors="coerce")
        if pd.isna(t): return "—"
        return t.tz_convert("America/Sao_Paulo").strftime("%H:%M:%S" if short else "%d/%m/%Y %H:%M:%S")
    except Exception:
        return "—"

def age(value):
    t=pd.to_datetime(value,utc=True,errors="coerce")
    return None if pd.isna(t) else (pd.Timestamp.now(tz="UTC")-t).total_seconds()

def details(row):
    d=row.get("detalhes") or {}
    if isinstance(d,str):
        try: d=json.loads(d)
        except ValueError: return {}
    return d if isinstance(d,dict) else {}

def recent(d):
    points=d.get("recent_prices")
    if not isinstance(points,list) or len(points)<2: return None
    try:
        f=pd.DataFrame(points)
        f["time"]=pd.to_datetime(f["time"],utc=True,errors="coerce")
        f["close"]=pd.to_numeric(f["close"],errors="coerce")
        f=f.dropna(subset=["time","close"]).set_index("time").sort_index()
        f=f[~f.index.duplicated(keep="last")]
        f=f[f["close"].map(math.isfinite)]
        return f if len(f)>=2 else None
    except (ValueError,TypeError,KeyError):
        return None

def style_chart(fig,height=330):
    fig.update_layout(height=height,template="plotly_dark",paper_bgcolor="#111c2d",plot_bgcolor="#111c2d",
        font=dict(color="#b9c8da"),margin=dict(l=12,r=12,t=25,b=12),hovermode="x unified",
        legend=dict(orientation="h",yanchor="bottom",y=1.02,x=0))
    fig.update_xaxes(gridcolor="#26364a",rangeslider_visible=False)
    fig.update_yaxes(gridcolor="#26364a",side="right",tickformat=".5f")
    return fig

def chart_recent(frame,advanced):
    f=frame.copy()
    x=f.index.tz_convert("America/Sao_Paulo").tz_localize(None)
    fig=go.Figure(go.Scatter(x=x,y=f.close,name="Fechamento",line=dict(color="#5eead4",width=2)))
    if advanced and len(f)>=21:
        for span,color in [(9,"#fbbf24"),(21,"#818cf8")]:
            fig.add_trace(go.Scatter(x=x,y=f.close.ewm(span=span,adjust=False).mean(),name=f"EMA {span} (janela)",line=dict(color=color,width=1.3)))
    style_chart(fig)
    fig.update_yaxes(autorange=True)
    st.plotly_chart(fig,use_container_width=True,config={"displaylogo":False,"scrollZoom":False})
    st.caption("Horário de Brasília · Fechamentos 1M publicados pelo motor, não ticks ao vivo." + (" EMAs locais calculadas apenas sobre a janela exibida; podem diferir das EMAs da estratégia." if advanced else ""))

CHECKS={
"trend_5m_consistent":"Consistência da tendência 5M","ema_5m":"Alinhamento EMA 5M","macd_5m":"Alinhamento MACD 5M","price_5m":"Preço vs. EMA 5M",
"ema_1m":"Alinhamento EMA 1M","macd_1m":"Alinhamento MACD 1M","price_1m":"Preço vs. EMA 1M",
"rsi_1m":"Faixa RSI 1M","momentum_1m":"Momentum 1M","candle_1m":"Direção do candle 1M"}
def indicators(metrics,checks):
    if not metrics and not checks:
        st.info("O motor não publicou indicadores para este ciclo. Isso pode ocorrer com mercado fechado ou sem confluência.")
        return
    if metrics:
        c1,c2,c3=st.columns(3)
        c1.metric("RSI · 1M",num(metrics.get("rsi_1m")))
        c2.metric("ATR · 1M",num(metrics.get("atr_pct_1m"),5,"%"))
        c3.metric("ATR · 5M",num(metrics.get("atr_pct_5m"),5,"%"))
        c1,c2,c3=st.columns(3)
        c1.metric("Consistência · 5M",num(metrics.get("trend_consistency_5m"),1,"%"))
        c2.metric("Distância EMA / ATR",num(metrics.get("ema_gap_5m_atr"),3))
        c3.metric("Momentum · 3M",num(metrics.get("momentum_3m"),6))
    if checks:
        st.dataframe(pd.DataFrame([{"Filtro":CHECKS.get(k,k),"Estado":"Alinhado" if v is True else "Não alinhado" if v is False else "Não informado"} for k,v in checks.items()]),hide_index=True,use_container_width=True)
    st.caption("RSI mede momentum; ATR mede volatilidade; EMA e MACD ajudam a avaliar tendência. Filtros são regras técnicas, não probabilidades de vitória.")

@st.cache_data(ttl=10,show_spinner=False)
def read_monitor():
    return listar_estado_monitoramento(limit=30)

def alert_sound():
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h",int(3500*math.sin(2*math.pi*660*i/16000)*max(0,1-i/4000))) for i in range(4000)))
    return buf.getvalue()

@st.fragment(run_every="15s")
def monitor(advanced):
    try:
        rows=read_monitor()
    except Exception:
        st.error("Monitoramento indisponível. Confira a URL, as credenciais e a permissão de leitura no Supabase.")
        return
    workers={r.get("provider"):r for r in rows if r.get("ativo")=="_WORKER"}
    assets=[r for r in rows if r.get("ativo")!="_WORKER"]
    if not assets:
        st.info("Aguardando a primeira publicação de ativos pelo motor.")
        return
    options={f"{r.get('ativo','?').replace('FOREX:','')} · {r.get('provider','?')}":r for r in assets}
    selected=st.selectbox("Ativo monitorado",list(options),key="monitor_asset")
    row=options[selected]
    d=details(row)
    w=workers.get(row.get("provider"),{})
    wd=details(w)
    wa=age(w.get("atualizado_em"))
    ra=age(row.get("atualizado_em"))
    healthy=wa is not None and -5<=wa<=300 and w.get("status") in ("observed","running")
    fresh=ra is not None and -5<=ra<=300 and row.get("status")=="observed"
    market,session=session_gate(row,w)
    market_label="Janela cadastrada" if market else "Pausado / não confirmado"
    c1,c2,c3,c4=st.columns(4)
    c1.metric("Motor na nuvem","Atualizado" if healthy else "Indisponível")
    c2.metric("Sessão Digital",market_label)
    c3.metric("Último ciclo",stamp(w.get("ultimo_ciclo"),True))
    c4.metric("Provedor",str(row.get("provider","—")).upper())
    if session.get("start") and session.get("end"):
        st.caption("Janela cadastrada: "+stamp(session["start"])+" → "+stamp(session["end"])+" BRT · abertura ao vivo não verificada.")
    if not healthy:
        st.error("Motor sem atualização confiável. Nenhuma leitura atual pode ser confirmada.")
    elif not fresh:
        st.warning("O ativo está desatualizado ou com erro. Leitura bloqueada.")
    elif market is False:
        st.info("Novas observações Digital e Forex pausadas. "+session.get("reason","Agenda não confirmada ou janela insuficiente."))
    elif market is not True:
        st.warning("Horário de mercado não confirmado neste ciclo.")
    if healthy and row.get("provider")=="twelvedata":
        calendars=wd.get("calendar_health")
        if isinstance(calendars,dict):
            for key,label in (("digital","Digital"),("forex","Forex")):
                item=calendars.get(key)
                if not isinstance(item,dict):
                    continue
                if item.get("renewal_due") is True:
                    st.warning(f"Agenda {label}: renovar ou confirmar horários. Validade até {stamp(item.get('valid_until'))} BRT; última janela termina {stamp(item.get('last_window_end'))} BRT. A agenda não confirma abertura ao vivo.")
                elif item.get("state")=="valid":
                    st.caption(f"Agenda {label} válida até {stamp(item.get('valid_until'))} BRT.")
        else:
            st.caption("Validade das agendas ainda não informada pelo motor.")
    candidate=row.get("sinal_candidato")
    quote=d.get("provider_revalidation") or {}
    confirmations=d.get("candidate_confirmations",0)
    required=d.get("required_confirmations",2)
    try: confirmed=int(confirmations)>=max(1,int(required))
    except (ValueError,TypeError): confirmed=False
    eligible=healthy and fresh and market is True
    validated=eligible and candidate in ("CALL","PUT") and confirmed and quote_is_current(quote)
    with st.container(border=True):
        a,b=st.columns([2,1])
        with a:
            st.caption("LEITURA TÉCNICA • SIMULAÇÃO")
            if not eligible:
                st.subheader("Aguardando dados válidos")
            elif candidate in ("CALL","PUT"):
                if validated:
                    st.subheader("Candidato revalidado: "+candidate)
                    st.warning("Cotação recente do provedor; não equivale a uma entrada confirmada na corretora.")
                else:
                    st.subheader("Aguardando confirmação")
                    st.caption("Candidato técnico em análise; ainda não está revalidado neste instante.")
            else:
                st.subheader("Aguardar · sem leitura confirmada")
            if healthy and fresh:
                st.write(row.get("motivo") or "Sem detalhe adicional.")
            else:
                st.caption("O estado anterior não representa uma oportunidade atual.")
        with b:
            score=d.get("technical_score") if eligible else None
            st.metric("Score técnico",num(score,0,"/100"))
            try:
                v=float(score)
                if math.isfinite(v): st.progress(min(1.,max(0.,v/100)))
            except (ValueError,TypeError): pass
            st.caption("Confluência de regras, não chance de acerto.")
        a,b,c=st.columns(3)
        a.metric("Último fechamento",num(d.get("last_close"),5))
        b.metric("Confirmações",f"{confirmations}/{required}" if eligible else "—")
        c.metric("Revalidação","Recente" if validated else "Sem validação atual")
        st.caption("Último candle fechado: "+stamp(row.get("ultimo_dado"))+" · horário de Brasília")
    sound=st.checkbox("Som de novas observações simuladas",key="research_sound",help="Opcional; o navegador pode bloquear reprodução automática.")
    if st.button("Testar som no site",key="test_alert_audio"):
        st.audio(alert_sound(),format="audio/wav")
        st.caption("Toque em reproduzir para testar o volume. Para receber avisos com o site fechado, use o grupo Telegram configurado no motor.")
    event=(d.get("research") or {})
    event_at=event.get("event_at")
    event_age=age(event_at)
    if eligible and event_age is not None and 0<=event_age<=150:
        st.success("Nova observação registrada na pesquisa simulada · "+stamp(event_at,True))
        if sound and st.session_state.get("last_sound_event")!=event_at:
            st.session_state["last_sound_event"]=event_at
            st.audio(alert_sound(),format="audio/wav",autoplay=True)
    profiles=event.get("experimental_profiles") or {}
    st.subheader("Acompanhamento das três estratégias")
    st.caption("Candidatos técnicos em pesquisa simulada; não são recomendações de operação.")
    for name,item in (("Conservadora",{"candidate":candidate,"confirmations":confirmations}),("Equilibrada",profiles.get("equilibrado") or {}),("Exploratória",profiles.get("exploratorio") or {})):
        signal=item.get("candidate")
        label=signal if eligible and signal in ("CALL","PUT") else ("AGUARDAR" if eligible and signal=="AGUARDAR" else "Sem leitura atual")
        st.write(f"**{name}: {label}**" + (f" · {item.get('confirmations',0)}/{required} confirmações" if eligible and signal in ("CALL","PUT") else ""))
    if eligible and any(item.get("ready") for item in profiles.values()):
        st.caption("Revalidação experimental: "+str(event.get("experimental_quote_state","Ainda não confirmada")))
    st.caption("Um candidato pode ser rejeitado ou expirar. Apenas observações registradas aparecem no histórico abaixo.")
    for trial in event.get("experimental_events") or []:
        elapsed=age(trial.get("event_at"))
        if eligible and elapsed is not None and 0<=elapsed<=150:
            st.info("Nova pesquisa simulada · "+trial["profile"]+" · "+trial["direction"]+" · "+stamp(trial.get("entry_at"),True))
            key=trial.get("event_at")
            if sound and st.session_state.get("last_experimental_sound")!=key:
                st.session_state["last_experimental_sound"]=key
                st.audio(alert_sound(),format="audio/wav",autoplay=True)
    st.subheader("Últimos sinais registrados em simulação")
    st.caption("Histórico persistente das três estratégias. Horários de Brasília. Um sinal vencido não é uma entrada atual.")
    try:
        snapshot=performance_snapshot()
        observations=snapshot["report"].get("recent_observations")
        if observations is None:
            st.info("Histórico detalhado aguardando atualização do banco.")
        elif not observations:
            st.info("Ainda não há observações simuladas registradas.")
        else:
            names={"technical-v2.1":"Conservadora","experimental-balanced-v1":"Equilibrada","experimental-exploratory-v1":"Exploratória"}
            records=[]
            now=pd.Timestamp.now(tz="UTC")
            for item in observations:
                entry=pd.Timestamp(item["entry_at"])
                target=pd.Timestamp(item["target_at"])
                status=item["status"]
                phase=("Encerrada" if now>=target or status!="PENDENTE" else ("Agendada em simulação" if now<entry else "Simulação em avaliação"))
                records.append({"Estratégia":names.get(item["strategy_version"],"Pesquisa"),"Direção":item["direction"],"Observado":entry.tz_convert("America/Sao_Paulo").strftime("%d/%m %H:%M"),"Expiração":str(item["expiration_minutes"])+"M","Fase":phase,"Resultado":status})
            st.caption("Até 60 avaliações mais recentes, incluindo cada expiração separadamente. A coluna de horário indica a entrada simulada.")
            st.dataframe(pd.DataFrame(records).rename(columns={"Observado":"Entrada simulada"}),hide_index=True,use_container_width=True)
    except Exception:
        st.warning("Histórico temporariamente indisponível. Não significa ausência de sinais.")
    st.subheader("Gráfico de mercado")
    frame=recent(d)
    if frame is not None:
        if not eligible: st.caption("Histórico publicado anteriormente; não representa cotação atual.")
        chart_recent(frame,advanced)
    else:
        st.info("Sem série recente publicada. O gráfico aparecerá quando houver candles disponíveis.")
    if advanced:
        st.subheader("Terminal técnico")
        c1,c2,c3=st.columns(3)
        c1.metric("Qualidade publicada",str(d.get("quality","—")))
        c2.metric("Atraso na coleta",num(d.get("feed_lag_seconds"),0," s"))
        c3.metric("Idade do estado",num(ra,0," s"))
        if not eligible: st.caption("Detalhes disponíveis são históricos, não atuais.")
        with st.expander("Indicadores e filtros da estratégia",expanded=True):
            diagnostics = d.get("direction_diagnostics") or {}
            if diagnostics:
                st.caption("Diagnóstico das duas direções: pontuação de regras, não probabilidade de acerto nem entrada.")
                for direction in ("CALL", "PUT"):
                    item = diagnostics.get(direction)
                    if item:
                        st.markdown(f"**{direction} — {num(item.get('score'),1,'/100')}**")
                        st.caption(f"Filtros obrigatórios: {item.get('mandatory_passed','—')}/{item.get('mandatory_total','—')}")
                        indicators(item.get("metrics") or {}, item.get("checks") or {})
            else:
                indicators(d.get("metrics") or {},d.get("checks") or {})
        with st.expander("Revalidação e rastreabilidade"):
            st.write("Estado:",quote.get("state","Sem registro"))
            st.write("Motivo da revalidação:",quote.get("reason","Sem tentativa neste ciclo"))
            st.write("Transporte:",quote.get("transport","—"))
            stream=wd.get("stream") or (d.get("research") or {}).get("stream") or {}
            if stream:
                st.write("WebSocket:",stream.get("state","—"))
                st.write("Idade da última cotação:",num(stream.get("quote_age_seconds"),1," s"))
                st.write("Cotações recebidas:",stream.get("ticks",0))
                st.write("Recebidas com até 15 s de atraso:",stream.get("fresh_ticks",0))
                st.caption("A idade no momento da análise também precisa estar dentro do limite.")
            st.write("Preço consultado:",num(quote.get("price"),5))
            st.write("Horário da cotação:",stamp(quote.get("quote_timestamp")))
            st.write("Validade atual:", "Recente" if validated else "Não confirmada")
            st.caption("Não há validação com preços da IQ Option.")
        with st.expander("Infraestrutura e consumo da API"):
            st.write("Versão do motor:",wd.get("worker_revision","Versão anterior / não identificada"))
            st.write("Duração do ciclo:",num(wd.get("cycle_duration_seconds"),2," s"))
            usage=wd.get("api_usage") or {}
            c1,c2=st.columns(2)
            c1.metric("Créditos no dia",num(usage.get("daily_usage"),0))
            c2.metric("Limite diário",num(usage.get("plan_daily_limit"),0))
            st.write("Orçamento local estimado:",wd.get("credit_budget") or "Sem registro")
            st.caption("A tela consulta o Supabase a cada 15 segundos; a frequência do motor e da fonte é independente.")

@st.cache_data(ttl=45,show_spinner=False)
def history(expiry,weekly):
    return obter_estatisticas_painel(expiry,semanal=weekly)

@st.cache_data(ttl=45,show_spinner=False)
def research():
    return obter_pesquisa_painel()

def performance_card(expiry,w,l,draw,pending,rate,missing=None):
    with st.container(border=True):
        st.markdown(f"**Expiração · {expiry} minuto(s)**")
        c1,c2=st.columns(2)
        c1.metric("Taxa sem empates","Sem amostra" if rate is None else num(rate,1,"%"))
        c2.metric("Avaliados",w+l+draw)
        c1,c2,c3=st.columns(3)
        c1.metric("Acertos",w);c2.metric("Erros",l);c3.metric("Empates",draw)
        if w+l:
            st.progress(w/(w+l),text="Proporção de acertos entre resultados decisivos")
        st.caption(f"Pendentes: {pending}"+(f" · Sem dados: {missing}" if missing is not None else ""))
        if w+l<30: st.caption("Amostra pequena: não comprova eficácia nem rentabilidade.")

@st.cache_data(ttl=5,show_spinner=False)
def performance_snapshot():
    from historico import obter_cliente
    response = (obter_cliente().table("trader_performance_snapshot")
                .select("report,updated_at").eq("id",True).limit(1).execute())
    if not response.data:
        raise RuntimeError("Resumo de desempenho ainda indisponível.")
    row = response.data[0]
    report = row["report"]
    if not isinstance(report,dict) or not {"activity","profiles"} <= report.keys():
        raise RuntimeError("Resumo de desempenho inválido.")
    return row

@st.fragment(run_every="30s")
def performance():
    st.subheader("Atividade do motor")
    st.caption("EUR/USD · desde o início da auditoria · ciclos observados, não operações.")
    try:
        snapshot=performance_snapshot()
        report=snapshot["report"]
        activity=report["activity"]
        c1,c2=st.columns(2)
        c1.metric("Análises realizadas",activity["analyses"])
        c2.metric("Sem candidato principal",activity["no_candidate"])
        c1,c2=st.columns(2)
        c1.metric("Ciclos com candidato principal",activity["main_candidates"])
        c2.metric("Bloqueios de revalidação principal",activity["main_blocks"])
        with st.expander("Atividade por estratégia e infraestrutura"):
            st.write("Ciclos com candidato · equilibrada:",activity["balanced_candidates"])
            st.write("Ciclos com candidato · exploratória:",activity["exploratory_candidates"])
            st.write("Ciclos com bloqueio de revalidação experimental:",activity["experimental_blocks"])
            st.write("Erros de coleta:",activity["errors"])
            st.write("Pausas por cota:",activity["quota_pauses"])
            st.caption("Um candidato pode persistir em vários ciclos ou aparecer em mais de um perfil. Os contadores não são entradas únicas nem devem ser somados.")
        st.caption("Último ciclo auditado: "+stamp(activity.get("last_cycle"),True)+" · início: "+stamp(activity.get("since"),True)+" · horário de Brasília")
        st.caption("Resumo atualizado: "+stamp(snapshot.get("updated_at"),True))
        st.divider()
        st.subheader("Desempenho por estratégia")
        st.caption("Pesquisa simulada na Twelve Data · EUR/USD · sem execução na corretora.")
        tabs=st.tabs(["Conservadora","Equilibrada","Exploratória"])
        for tab,key in zip(tabs,("conservadora","equilibrada","exploratoria")):
            with tab:
                profile=report["profiles"][key]
                total=sum(sum(profile[str(e)][s] for s in ("ACERTO","ERRO","EMPATE","PENDENTE","SEM_DADOS")) for e in (1,5))
                if total == 0:
                    st.info("Nenhuma observação simulada registrada neste perfil. As análises e os candidatos bloqueados continuam na auditoria.")
                cols=st.columns(2)
                for col,expiry in zip(cols,(1,5)):
                    with col:
                        d=profile[str(expiry)]
                        performance_card(expiry,d["ACERTO"],d["ERRO"],d["EMPATE"],d["PENDENTE"],d["taxa"],d["SEM_DADOS"])
    except Exception:
        st.warning("Resumo das três estratégias temporariamente indisponível. Os dados anteriores continuam preservados.")
        try:
            report=research()
            st.caption("Resumo de contingência · estratégia conservadora.")
            for expiry in (1,5):
                d=report[expiry]
                performance_card(expiry,d["ACERTO"],d["ERRO"],d["EMPATE"],d["PENDENTE"],d["taxa"],d["SEM_DADOS"])
        except Exception:
            st.caption("Resumo de contingência indisponível.")
    st.divider()
    st.subheader("Histórico anterior")
    st.caption("Base legada, separada da pesquisa atual. Não representa desempenho confirmado da estratégia nova.")
    period=st.radio("Período",["Esta semana","Histórico geral"],horizontal=True)
    try:
        cols=st.columns(2)
        for col,expiry in zip(cols,(1,5)):
            with col:
                d=history(expiry,period=="Esta semana")
                performance_card(expiry,d["acertos"],d["erros"],d["empates"],d["pendentes"],d["taxa"])
    except Exception:
        st.warning("Estatísticas indisponíveis. Execute a migração painel_resumos no Supabase; não conceda acesso direto à tabela.")

@st.cache_data(ttl=60,show_spinner=False)
def manual_data(asset):
    return tuple(calculate_indicators(get_market_data(asset,m)) for m in (1,5))

def candle_chart(frame,minutes,advanced):
    f=frame.tail(90).copy()
    x=f.index.tz_convert("America/Sao_Paulo").tz_localize(None)
    rows=3 if advanced else 1
    fig=make_subplots(rows=rows,cols=1,shared_xaxes=True,vertical_spacing=.06,row_heights=[.6,.2,.2] if advanced else [1])
    fig.add_trace(go.Candlestick(x=x,open=f.open,high=f.high,low=f.low,close=f.close,name="Candles",
        increasing_line_color="#2dd4bf",decreasing_line_color="#fb7185"),row=1,col=1)
    for key,color in [("EMA9","#fbbf24"),("EMA21","#818cf8")]:
        fig.add_trace(go.Scatter(x=x,y=f[key],name=key,line=dict(color=color,width=1.2)),row=1,col=1)
    if advanced:
        fig.add_trace(go.Scatter(x=x,y=f.RSI,name="RSI",line=dict(color="#c4b5fd")),row=2,col=1)
        for level in (30,70): fig.add_hline(y=level,line_dash="dot",line_color="#64748b",row=2,col=1)
        fig.add_trace(go.Scatter(x=x,y=f.MACD,name="MACD",line=dict(color="#60a5fa")),row=3,col=1)
        fig.add_trace(go.Scatter(x=x,y=f.MACD_SIGNAL,name="Sinal MACD",line=dict(color="#fbbf24")),row=3,col=1)
        fig.add_trace(go.Bar(x=x,y=f.MACD-f.MACD_SIGNAL,name="Histograma",marker_color="#64748b"),row=3,col=1)
    style_chart(fig,620 if advanced else 370)
    if advanced:
        fig.update_yaxes(range=[0,100],tickformat=".0f",row=2,col=1)
        fig.update_yaxes(tickformat=".6f",row=3,col=1)
    st.plotly_chart(fig,use_container_width=True,config={"displaylogo":False,"scrollZoom":False})
    st.caption(f"Yahoo Finance · {minutes}M · horário de Brasília · referência, não cotação da corretora.")

def manual(advanced):
    st.subheader("Consulta manual")
    st.caption("Fonte separada: Yahoo Finance. Consulta sob demanda; não publica candidatos no motor nem registra operações.")
    assets={"EUR/USD":"EURUSD","GBP/USD":"GBPUSD","USD/JPY":"USDJPY","AUD/USD":"AUDUSD","USD/CHF":"USDCHF","EUR/GBP":"EURGBP"}
    name=st.selectbox("Par de moedas",list(assets),key="manual_asset")
    minutes=st.radio("Gráfico", [1,5],format_func=lambda m:f"{m} minuto(s)",horizontal=True)
    if st.button("Consultar mercado",type="primary",use_container_width=True):
        try:
            with st.spinner("Consultando candles fechados..."):
                a,b=manual_data(assets[name])
            st.session_state["manual_result"]=(name,pd.Timestamp.now(tz="UTC"),a,b)
        except Exception as e:
            st.session_state.pop("manual_result",None)
            st.warning(str(e))
    saved=st.session_state.get("manual_result")
    if saved is None or saved[0]!=name:
        st.info("Selecione um par e consulte para abrir o gráfico.")
        return
    _,when,a,b=saved
    st.caption("Consulta realizada às "+stamp(when)+"; use o botão para renovar.")
    result=analyze_market(a,b)
    st.write(result["reason"])
    st.caption("Leitura de referência; não é uma entrada validada.")
    if advanced:
        f=a if minutes==1 else b
        c1,c2,c3=st.columns(3)
        c1.metric("RSI",num(f.RSI.iloc[-1]))
        c2.metric("ATR",num(f.ATR.iloc[-1],6))
        c3.metric("MACD",num(f.MACD.iloc[-1],6))
        c1,c2=st.columns(2)
        c1.metric("Mínima · 20 candles",num(f.low.tail(20).min(),5))
        c2.metric("Máxima · 20 candles",num(f.high.tail(20).max(),5))
        st.caption("Extremos da janela observada, não níveis garantidos de suporte/resistência.")
    candle_chart(a if minutes==1 else b,minutes,advanced)
    if advanced:
        with st.expander("Filtros e métricas da estratégia"):
            indicators(result.get("metrics") or {},result.get("checks") or {})

@st.fragment(run_every="15s")
def forex_market(advanced):
    try:
        rows=read_monitor()
        def chart_callback(row,advanced):
            frame=recent(details(row))
            if frame is not None:
                chart_recent(frame,advanced)
            else:
                st.info("Aguardando série de preços de referência.")
        forex_monitor(rows,chart_callback,advanced)
    except Exception:
        st.warning("Estado Forex temporariamente indisponível.")

model=st.radio("Modalidade",["Digital","Forex"],horizontal=True,key="dual_model")
mode=st.radio("Modo de visualização",["Essencial","Detalhado"],horizontal=True,help="Detalhado abre indicadores e rastreabilidade.")
advanced=mode=="Detalhado"
section=st.radio("Área de trabalho",["Mercado","Desempenho","Laboratórios","Aprendizado IA","Validação","Telegram","Consulta manual"],horizontal=True)
if section=="Mercado":
    if model=="Digital":
        monitor(advanced)
    else:
        forex_market(advanced)
elif section=="Desempenho":
    dual_performance(model.lower(),advanced)
    if advanced and model=="Digital":
        performance()
elif section=="Laboratórios":
    laboratories(advanced)
elif section=="Aprendizado IA":
    learning_panel()
elif section=="Validação":
    reliability_panel()
elif section=="Telegram":
    telegram_panel()
else:
    manual(advanced)

st.divider()
st.caption("TRADER AI PRO V27 · Pesquisa simulada · Referência IQ Option histórica, sem feed em tempo real ou liquidação verificada · Não executa operações nem garante resultados financeiros.")
