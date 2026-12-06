"""Read-only historical IQ Option comparison; never an execution result."""

TABLE = "validacoes_iq_v1"
STATUSES = {"ACERTO", "ERRO", "EMPATE"}
MAX_ROWS = 1000


def summarize(rows):
    def group(items):
        n = len(items)
        agree = sum(r["original_status"] == r["iq_status"] for r in items)
        return {"total": n, "agree": agree, "disagree": n - agree,
                "agreement": 100 * agree / n if n else None,
                "original_green": sum(r["original_status"] == "ACERTO" for r in items),
                "reference_green": sum(r["iq_status"] == "ACERTO" for r in items)}

    for r in rows:
        if (r.get("expiration_minutes") not in (1, 5)
                or r.get("original_status") not in STATUSES
                or r.get("iq_status") not in STATUSES
                or r.get("settlement_verified") is not False
                or r.get("sample_type") != "MANUAL_SELECTED"
                or r.get("method_version") != "MID_EXACT_SECOND_V1"):
            raise ValueError("Amostra incompatível com o método V1.")
    return {"all": group(rows), **{m: group([r for r in rows if r["expiration_minutes"] == m]) for m in (1, 5)}}


def read_comparisons(client):
    response = (client.table(TABLE)
                .select("expiration_minutes,original_status,iq_status,settlement_verified,sample_type,method_version", count="exact")
                .limit(MAX_ROWS).execute())
    rows = response.data
    if not isinstance(rows, list) or response.count != len(rows):
        raise ValueError("Leitura incompleta; estatísticas não calculadas.")
    return summarize(rows)


def render_iq_compatibility():
    import streamlit as st
    from historico import obter_cliente

    st.markdown("**IQ Option • Compatibilidade histórica (V1)**")
    st.caption("EUR/USD · Twelve Data × referência histórica de opções · somente amostra manual.")
    st.caption("Diagnóstico de conexão V27.1")
    try:
        email = st.secrets["IQ_READER_EMAIL"]
        password = st.secrets["IQ_READER_PASSWORD"]
        if not isinstance(email, str) or not email.strip() or not isinstance(password, str) or not password:
            raise ValueError("Credencial ausente.")
    except Exception:
        st.warning("IQ-01: confira os nomes e valores dos dois Secrets da conta técnica.")
        return
    try:
        client = obter_cliente()
        login = client.auth.sign_in_with_password({"email": email.strip(), "password": password})
        if not login.session:
            raise RuntimeError("Sessão não estabelecida.")
    except Exception as exc:
        code = getattr(exc, "code", None)
        if code in ("invalid_credentials", "email_not_confirmed", "over_request_rate_limit", "over_email_send_rate_limit"):
            st.warning("IQ-02: autenticação não concluída (" + code + ").")
        else:
            st.warning("IQ-02: autenticação não concluída. Confira a conta técnica e a conexão Auth.")
        return
    try:
        report = read_comparisons(client)
    except Exception as exc:
        code = getattr(exc, "code", None)
        if code in ("42501", "PGRST205", "PGRST301", "PGRST302"):
            st.warning("IQ-03: leitura não concluída (" + code + ").")
        else:
            st.warning("IQ-03: leitura indisponível ou incompleta; nenhum percentual calculado.")
        return
    overall = report["all"]
    if not overall["total"]:
        st.info("Nenhuma comparação histórica registrada.")
        return
    a, b = st.columns(2)
    a.metric("Comparações", overall["total"])
    b.metric("Concordância da amostra", f"{overall['agreement']:.2f}%")
    a, b = st.columns(2)
    a.metric("Coincidentes", overall["agree"])
    b.metric("Divergentes", overall["disagree"])
    data = []
    for m in (1, 5):
        g = report[m]
        data.append({"Expiração": f"M{m}", "Amostra": g["total"],
                     "Coincidentes": g["agree"], "Divergentes": g["disagree"],
                     "Concordância": f"{g['agreement']:.2f}%" if g["agreement"] is not None else "Sem amostra"})
    st.dataframe(data, hide_index=True, use_container_width=True)
    st.caption(f"GREENs direcionais na amostra: Twelve Data {overall['original_green']} | referência IQ {overall['reference_green']}. Sem liquidações verificadas.")
    st.warning("Amostra selecionada, não representativa. Concordância não é assertividade geral nem comprovação de lucro. Sem coleta recorrente ou preços IQ em tempo real.")
