"""V28 offline presentation. No Telegram sender, database or live connection.

The same read-only view is used for the standalone dashboard and Telegram
preview. Never merge profile/horizon counts into a single accuracy number.
"""
from math import isfinite
from html import escape

from iq_mcp_accuracy_lab import VERSION, PROFILES, TARGET
from iq_mcp_feed import IQMarketDataError, market_for, _utc

NOTICE = "SIMULAÇÃO • NÃO É SINAL DE ENTRADA"
SOURCE = "Dados sintéticos do laboratório MCP"
DISCLAIMER = "Preços de entrada e liquidação da corretora não validados."


def _count(metrics, key):
    n = metrics.get(key)
    if type(n) is not int or n < 0:
        raise IQMarketDataError("Contagem inválida no relatório.")
    return n


def _percent(numerator, denominator):
    return f"{100*numerator/denominator:.2f}%" if denominator else "Sem amostra"


def report_view(report):
    if (not isinstance(report, dict) or report.get("version") != VERSION
            or report.get("mode") != "SIMULATION_ONLY"
            or report.get("broker_verified") is not False
            or report.get("promotion_allowed") is not False
            or report.get("target") != TARGET):
        raise IQMarketDataError("Relatório experimental não confirmado.")
    start, end, cutoff = map(_utc, (report.get("test_start"), report.get("test_end"), report.get("as_of")))
    if not start < end <= cutoff:
        raise IQMarketDataError("Período inválido.")
    groups = report.get("groups")
    if not isinstance(groups, list) or len(groups) > 12:
        raise IQMarketDataError("Grupos inválidos.")
    rows, seen = [], set()
    for group in groups:
        if not isinstance(group, dict):
            raise IQMarketDataError("Grupo inválido.")
        market = market_for(group.get("product"), group.get("asset"))
        profile, expiry = group.get("profile"), group.get("expiry_minutes")
        if profile not in PROFILES or type(expiry) is not int or expiry not in (1,5):
            raise IQMarketDataError("Perfil ou horizonte inválido.")
        key = (market.product,market.name,profile,expiry)
        if key in seen:
            raise IQMarketDataError("Grupo duplicado.")
        seen.add(key)
        m=group.get("metrics")
        if not isinstance(m,dict) or m.get("broker_verified") is not False:
            raise IQMarketDataError("Métricas não confirmadas.")
        g,r,t,p,c,w,n,a,d = (_count(m,k) for k in
                            ("green","red","ties","pending","cancelled","no_candidate",
                             "opportunities","accepted","decisive"))
        if d != g+r or a != d+t+p or n != a+c+w:
            raise IQMarketDataError("Totais inconsistentes.")
        independent_n,independent_g = (_count(m,k) for k in ("nonoverlap_decisive","nonoverlap_green"))
        if independent_n > d or independent_g > min(g,independent_n):
            raise IQMarketDataError("Amostra não sobreposta inconsistente.")
        sufficient = (independent_n >= 200 and _count(m,"nonoverlap_decisive_days") >= 10)
        if m.get("sample_sufficient_for_review") is not sufficient:
            raise IQMarketDataError("Estado da amostra inconsistente.")
        rows.append({"market":market.product.upper(),"asset":market.name,
                     "profile":profile,"expiry":f"M{expiry}",
                     "green":g,"red":r,"ties":t,"pending":p,"cancelled":c,
                     "no_candidate":w,"opportunities":n,"accuracy":_percent(g,d),
                     "coverage":_percent(a,n),
                     "nonoverlap_decisive":independent_n,
                     "sample":"Revisão estatística" if sufficient else "Amostra insuficiente"})
    return {"notice":NOTICE,"source":SOURCE,"disclaimer":DISCLAIMER,
            "start":start.isoformat(),"end":end.isoformat(),"as_of":cutoff.isoformat(),
            "target":"80% (meta de pesquisa)","rows":rows,
            "real_accuracy":"Não comprovada","delivery_enabled":False}


def telegram_preview(report):
    """Pure escaped HTML preview; cannot transmit to Telegram."""
    view=report_view(report)
    lines=["<b>TRADER AI PRO | V28 • PRÉVIA DE LABORATÓRIO</b>",
           "<b>"+NOTICE+"</b>",SOURCE,"Meta de pesquisa: 80%",
           DISCLAIMER]
    for row in view["rows"]:
        lines.extend(["",f"<b>{escape(row['market'])} | {escape(row['asset'])} | {row['expiry']}</b>",
                      f"Perfil: {escape(row['profile'])}",
                      f"Taxa simulada: {row['accuracy']} • Cobertura: {row['coverage']}",
                      f"GREEN: {row['green']} | RED: {row['red']} | Empate: {row['ties']}",
                      f"Cancelados: {row['cancelled']} | Pendentes: {row['pending']}",
                      row["sample"]])
    if not view["rows"]:
        lines.append("Sem amostra disponível.")
    lines.extend(["","Assertividade real: não comprovada.","Envio desativado."])
    message="\n".join(lines)
    if len(message)>4000:
        raise IQMarketDataError("Prévia excede tamanho seguro.")
    return message


def render_lab(report, st):
    """Standalone Streamlit component with no production wiring."""
    view=report_view(report)
    st.warning(view["notice"])
    st.caption(view["source"]+" • "+view["disclaimer"])
    st.metric("Meta de pesquisa",view["target"])
    st.metric("Assertividade real",view["real_accuracy"])
    st.caption(view["start"]+" → "+view["end"]+" (UTC)")
    if view["rows"]:
        st.dataframe(view["rows"],hide_index=True,use_container_width=True)
    else:
        st.info("Sem amostra disponível.")
    st.caption("Não somar perfis ou horizontes como amostras independentes.")
    st.code(telegram_preview(report),language="html")
