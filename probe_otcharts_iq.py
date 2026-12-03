"""Explicit one-request catalogue check; no broker login, orders, or automation."""
import json
import os
import urllib.request
import urllib.error

def inspect_catalogue():
    key=os.environ.get("OTCHARTS_API_KEY","").strip()
    if not key:
        raise RuntimeError("OTCHARTS_API_KEY ausente. Nenhuma consulta realizada.")
    request=urllib.request.Request("https://otcharts.com/v1/symbols?venue=iq",
        headers={"Authorization":"Bearer "+key,"Accept":"application/json"})
    # Reject redirects rather than sending a credential to another host.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    try:
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=10) as response:
            payload=json.loads(response.read(2_000_000))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Catálogo indisponível (HTTP {exc.code}). Nenhuma repetição automática.") from None
    except Exception:
        raise RuntimeError("Catálogo indisponível. Nenhuma repetição automática.") from None
    if payload.get("venue")!="iq" or not isinstance(payload.get("symbols"),list):
        raise RuntimeError("Catálogo inválido; nenhuma fonte aprovada.")
    matches=[]
    for item in payload["symbols"]:
        if not isinstance(item,dict):
            continue
        symbol=str(item.get("symbol",""))
        name=str(item.get("name",""))
        normalized=(symbol+" "+name).upper().replace("/","").replace(" ","")
        if "EURUSD" not in normalized:
            continue
        matches.append({"symbol":symbol,"name":name,"isOtc":item.get("isOtc"),"open":item.get("open"),
            "exact_instrument_candidate":symbol.casefold()=="eurusd-op" and item.get("isOtc") is False})
    return {"venue":"iq","candidates":matches,"broker_settlement_verified":False,
            "note":"Catálogo não prova preços de liquidação. Nenhuma fonte foi ativada."}

if __name__=="__main__":
    try:
        print(json.dumps(inspect_catalogue(),ensure_ascii=False,indent=2))
    except RuntimeError as exc:
        print(str(exc))
        raise SystemExit(1)
