#!/usr/bin/env python3
"""Raccoglie le notizie spaziali, le ordina per rilevanza e genera site/index.html.

Usa solo la libreria standard di Python.

  python aggiorna.py            aggiorna se l'ultima raccolta ha circa due giorni
  python aggiorna.py --forza    aggiorna subito
  python aggiorna.py --solo-pagina   rigenera la pagina dai dati salvati
"""
import argparse
import base64
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

QUI = Path(__file__).resolve().parent
DATI = QUI / "data" / "news.json"
PAGINA = QUI / "site" / "index.html"
ROMA = ZoneInfo("Europe/Rome")
MESI = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()

# Parole troppo comuni nel settore per dire che due articoli parlano dello stesso fatto.
COMUNI = set("""the and for with from that this has have its into after over will more than new how why what
del della delle dei degli dal dalla con per una uno che nel nella sono gli alla alle più cosa sul sulla suo sua
space spazio spaziale spaziali nasa esa asi spacex launch launches launched lancio lanci lanciati lanciato rocket
razzo mission missione missioni satellite satellites satelliti orbit orbita falcon starlink first prima primo primi
2025 2026 2027 2028 2029 2030""".split())


# ---------- raccolta ----------

def scarica(url):
    richiesta = urllib.request.Request(url, headers={"User-Agent": "space-updates/1.0 (lettore RSS personale)"})
    for tentativo in range(3):
        try:
            with urllib.request.urlopen(richiesta, timeout=30) as risposta:
                return risposta.read()
        except OSError:
            if tentativo == 2:
                raise
            time.sleep(3 * (tentativo + 1))


def pulisci(testo, massimo=None):
    testo = re.sub(r"<(script|style)\b.*?</\1>", " ", testo or "", flags=re.S | re.I)
    testo = html.unescape(re.sub(r"<[^>]+>", " ", testo))
    testo = re.sub(r"\s+", " ", testo).strip()
    testo = re.sub(r"\s*(The post|L'articolo|L’articolo) .{0,300}$", "", testo)
    testo = re.sub(r"\s*\[(…|\.\.\.)\]$", "…", testo)
    if massimo and len(testo) > massimo:
        testo = testo[:massimo].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"
    return testo


def leggi_data(testo):
    try:
        data = datetime.fromisoformat(testo.replace("Z", "+00:00"))
    except ValueError:
        data = parsedate_to_datetime(testo)
    return data if data.tzinfo else data.replace(tzinfo=timezone.utc)


def articolo(titolo, url, fonte, data, sommario, lingua, peso):
    return {"titolo": pulisci(titolo), "url": url.strip(), "fonte": fonte,
            "data": leggi_data(data).astimezone(timezone.utc).isoformat(),
            "sommario": pulisci(sommario, 180), "lingua": lingua, "peso": peso}


def leggi_api(contenuto, testate):
    risultati = []
    for voce in json.loads(contenuto)["results"]:
        if voce["news_site"] in testate:
            risultati.append(articolo(voce["title"], voce["url"], voce["news_site"], voce["published_at"],
                                      voce.get("summary"), "en", testate[voce["news_site"]]))
    return risultati


def leggi_rss(contenuto, feed):
    risultati = []
    for voce in ET.fromstring(contenuto).iter("item"):
        titolo, link, data = (voce.findtext(c) for c in ("title", "link", "pubDate"))
        if titolo and link and data:
            risultati.append(articolo(titolo, link, feed["nome"], data, voce.findtext("description"),
                                      feed["lingua"], feed["peso"]))
    return risultati


def raccogli(config):
    articoli, errori = [], []
    api = config["api"]
    richieste = [{"limit": 100, "offset": 100 * n} for n in range(api["pagine"])]
    richieste += [{"limit": 40, "title_contains_one": parole} for parole in api["ricerche"]]
    lavori = [("Spaceflight News API", api["indirizzo"] + "?" + urllib.parse.urlencode(r),
               lambda c: leggi_api(c, api["testate"])) for r in richieste]
    lavori += [(f["nome"], f["url"], lambda c, f=f: leggi_rss(c, f)) for f in config["feed"]]
    for nome, url, leggi in lavori:
        try:
            trovati = leggi(scarica(url))
            print(f"{nome}: {len(trovati)} articoli")
            articoli += trovati
        except Exception as errore:  # una fonte guasta non deve fermare le altre
            print(f"ATTENZIONE {nome}: {errore}", file=sys.stderr)
            if nome not in errori:
                errori.append(nome)
    return articoli, errori


# ---------- selezione ----------

def conta(parole, testo):
    return sum(bool(re.search(p if p.startswith("\\b") else r"\b" + p, testo, re.I)) for p in parole)


@lru_cache(maxsize=None)
def termini(titolo):
    piatto = unicodedata.normalize("NFKD", titolo).encode("ascii", "ignore").decode().lower()
    piatto = re.sub(r"\bvega[- ]c\b", "vegac", piatto)
    return {t for t in re.findall(r"[a-z0-9]{3,}", piatto) if t not in COMUNI}


def stesso_fatto(a, b):
    if a["url"] == b["url"]:
        return True
    if abs(leggi_data(a["data"]) - leggi_data(b["data"])) > timedelta(days=2):
        return False
    ta, tb = termini(a["titolo"]), termini(b["titolo"])
    comuni = len(ta & tb)
    # "Vega-C" con un secondo termine in comune basta: è un lancio raro.
    if "vegac" in ta & tb and comuni >= 2:
        return True
    return comuni >= 3 and comuni / min(len(ta), len(tb)) >= 0.4


def paesi_di(gruppo, config):
    """I paesi citati nei titoli; se non ce ne sono, quelli della fonte o dell'estratto."""
    titoli = " | ".join(a["titolo"] for a in gruppo)
    trovati = [p["id"] for p in config["paesi"] if conta(p["parole"], titoli)]
    fonti = {a["fonte"] for a in gruppo}
    fissi = {f["nome"]: f["paese"] for f in config["feed"] if f.get("paese")}
    trovati += [fissi[f] for f in fonti if f in fissi]
    if not trovati:
        trovati = [p["id"] for p in config["paesi"] if fonti & set(p.get("fonti", []))]
    if not trovati:
        trovati = [p["id"] for p in config["paesi"] if conta(p["parole"], gruppo[0]["sommario"])]
    return sorted(set(trovati))


def seleziona(articoli, config, adesso):
    """Filtra, unisce gli articoli sullo stesso fatto e assegna punti, sezione e paesi."""
    limite = adesso - timedelta(days=config["giorni_di_riserva"])
    validi = [a for a in {a["url"]: a for a in articoli}.values()
              if a["url"].startswith(("https://", "http://")) and a["titolo"]
              and limite <= leggi_data(a["data"]) <= adesso + timedelta(hours=1)
              and not any(re.search(p, a["titolo"].replace("’", "'"), re.I) for p in config["escludi"])]
    # L'italiano passa davanti, così il titolo principale di un gruppo è in italiano se esiste.
    validi.sort(key=lambda a: (a["lingua"] != "it", -a["peso"], a["data"]))

    gruppi = []
    for a in validi:
        gruppo = next((g for g in gruppi if any(stesso_fatto(a, b) for b in g)), None)
        gruppo.append(a) if gruppo else gruppi.append([a])

    notizie = []
    for gruppo in gruppi:
        capo = gruppo[0]
        altre = {}
        for a in gruppo[1:]:
            if a["fonte"] != capo["fonte"]:
                altre.setdefault(a["fonte"], a["url"])
        ultima = max(leggi_data(a["data"]) for a in gruppo)
        eta = (adesso - ultima).total_seconds() / 86400
        punti = (4 * len(altre) + capo["peso"] + 1.5 * min(3, conta(config["parole_importanti"], capo["titolo"]))
                 + 3 * max(0, 1 - eta / config["giorni_di_notizie"]))
        voti = {s["id"]: 3 * conta(s["parole"], capo["titolo"]) + conta(s["parole"], capo["sommario"])
                for s in config["sezioni"]}
        # A parità vince la sezione più lontana dalla Terra; senza indizi si resta "A terra".
        sezione = max(reversed(voti), key=voti.get) if any(voti.values()) else config["sezioni"][0]["id"]
        notizie.append({**{k: capo[k] for k in ("titolo", "url", "fonte", "data", "sommario", "lingua")},
                        "altre": altre, "sezione": sezione, "paesi": paesi_di(gruppo, config),
                        "recente": eta <= config["giorni_di_notizie"], "punti": round(punti, 2)})
    notizie.sort(key=lambda n: -n["punti"])
    return notizie


def riempi(candidate, minimo, massimo):
    """Le recenti per rilevanza; se sono meno del minimo, completa con le ultime uscite prima."""
    scelte = [n for n in candidate if n["recente"]][:massimo]
    vecchie = sorted((n for n in candidate if not n["recente"]), key=lambda n: n["data"], reverse=True)
    return scelte + vecchie[:max(0, minimo - len(scelte))]


def componi(notizie, config):
    minimo = config["notizie_minime"]
    primo = riempi(notizie, 3, 3)
    resto = [n for n in notizie if n not in primo]
    return {"primo_piano": primo,
            "paesi": {p["id"]: riempi([n for n in notizie if p["id"] in n["paesi"]], minimo, config["notizie_per_paese"])
                      for p in config["paesi"]},
            "sezioni": {s["id"]: riempi([n for n in resto if n["sezione"] == s["id"]], minimo, config["notizie_per_sezione"])
                        for s in config["sezioni"]}}


# ---------- pagina ----------

def giorno(data):
    d = leggi_data(data).astimezone(ROMA)
    return f"{d.day} {MESI[d.month - 1]}"


def blocco(n, livello, sommario=True):
    e = html.escape
    lingua = "" if n["lingua"] == "it" else f' lang="{e(n["lingua"])}"'
    nota = "" if n["lingua"] == "it" else ", in inglese"
    corpo = f'<p class="sommario"{lingua}>{e(n["sommario"])}</p>' if sommario and n["sommario"] else ""
    altre = ""
    if n["altre"]:
        link = ", ".join(f'<a href="{e(u)}">{e(f)}</a>' for f, u in n["altre"].items())
        altre = f'<p class="altre">Ne parlano anche {link}</p>'
    return (f'<article><h{livello}><a href="{e(n["url"])}"{lingua}>{e(n["titolo"])}</a></h{livello}>{corpo}'
            f'<p class="fonte">{e(n["fonte"])}{nota}, <time datetime="{e(n["data"])}">{giorno(n["data"])}</time></p>'
            f'{altre}</article>')


def genera(dati, config):
    primo_piano = dati["primo_piano"]
    bande, menu, menu_paesi, paesi = [], [], [], []
    for p in config["paesi"]:
        voci = dati["paesi"].get(p["id"])
        if voci:
            menu_paesi.append(f'<li><a href="#{p["id"]}">{html.escape(p["nome"])}</a></li>')
            paesi.append(f'<section id="{p["id"]}" class="paese"><h3>{html.escape(p["nome"])}</h3>'
                         + "".join(blocco(n, 4, sommario=False) for n in voci) + "</section>")
    for s in config["sezioni"]:
        voci = dati["sezioni"].get(s["id"])
        if voci:
            menu.append(f'<li><a href="#{s["id"]}">{html.escape(s["nome"])}</a></li>')
            bande.append(f'<section id="{s["id"]}" class="banda"><div class="dentro"><header><h2>{html.escape(s["nome"])}</h2>'
                         f'<p>{html.escape(s["distanza"])}</p></header><div class="lista">'
                         + "".join(blocco(n, 3) for n in voci) + "</div></div></section>")
    aggiornato = leggi_data(dati["aggiornato"]).astimezone(ROMA)
    fonti = sorted({f["nome"] for f in config["feed"]} | set(config["api"]["testate"]), key=str.lower)
    avviso = ""
    if dati.get("errori"):
        avviso = f'<p>In questo aggiornamento non hanno risposto: {html.escape(", ".join(dati["errori"]))}.</p>'
    valori = {
        "FONT": base64.b64encode((QUI / "assets" / "archivo.woff2").read_bytes()).decode(),
        "AGGIORNATO": f"{aggiornato.day} {MESI[aggiornato.month - 1]} {aggiornato.year}, ore {aggiornato:%H:%M}",
        "MENU": "".join(menu),
        "PRIMO": blocco(primo_piano[0], 2) if primo_piano else "<p>Nessuna notizia negli ultimi giorni.</p>",
        "SECONDI": "".join(blocco(n, 2) for n in primo_piano[1:]),
        "MENU_PAESI": "".join(menu_paesi), "PAESI": "".join(paesi), "BANDE": "".join(bande), "FONTI": html.escape(", ".join(fonti)), "AVVISO": avviso,
    }
    modello = (QUI / "template.html").read_text(encoding="utf-8")
    PAGINA.parent.mkdir(exist_ok=True)
    PAGINA.write_text(re.sub(r"\{\{(\w+)\}\}", lambda m: valori[m[1]], modello), encoding="utf-8")


def segnala(aggiornato):
    """Dice a GitHub Actions se c'è qualcosa da pubblicare."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"aggiornato={'true' if aggiornato else 'false'}\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--forza", action="store_true")
    p.add_argument("--solo-pagina", action="store_true")
    opzioni = p.parse_args()
    config = json.loads((QUI / "config.json").read_text(encoding="utf-8"))
    dati = json.loads(DATI.read_text(encoding="utf-8")) if DATI.exists() else None
    adesso = datetime.now(timezone.utc)

    if not opzioni.solo_pagina:
        if dati and not opzioni.forza:
            ore = (adesso - leggi_data(dati["aggiornato"])).total_seconds() / 3600
            if ore < config["ore_tra_aggiornamenti"]:
                print(f"Ultimo aggiornamento {ore:.0f} ore fa: niente da fare.")
                return segnala(False)
        articoli, errori = raccogli(config)
        notizie = seleziona(articoli, config, adesso)
        if not notizie:
            sys.exit("Nessuna notizia raccolta: la pagina precedente resta com'è.")
        dati = {"aggiornato": adesso.isoformat(timespec="seconds"), "errori": errori, **componi(notizie, config)}
        DATI.parent.mkdir(exist_ok=True)
        DATI.write_text(json.dumps(dati, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    genera(dati, config)
    segnala(True)
    for gruppo in ("paesi", "sezioni"):
        print(gruppo, {k: len(v) for k, v in dati[gruppo].items()})


if __name__ == "__main__":
    main()
