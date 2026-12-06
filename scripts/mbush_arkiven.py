#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mbush_arkiven.py — Mbush (ose rimbush) arkivën e lajmeve për një periudhë të kaluar.

PSE DUHET: feed-i RSS i zakonshëm mban vetëm 10–50 artikujt e fundit, ndaj skripti ditor
s'mund të shohë lajmet e javëve të kaluara. Ky skript përdor dy rrugë që shkojnë më larg në kohë:

  1. WordPress REST API  →  https://media.al/wp-json/wp/v2/posts?after=...&before=...&per_page=100
     Shumica e mediave shqiptare janë ndërtuar me WordPress. API-ja jep çdo artikull të një
     periudhe, me datë, titull, tekst dhe kategori, 100 artikuj për faqe.
  2. RSS i faqosur        →  https://media.al/feed/?paged=2, 3, 4 …
     Nëse API-ja është e mbyllur, lexojmë faqet e vjetra të feed-it derisa të arrijmë datën e fillimit.

Artikujt e gjetur kalojnë në të NJËJTIN "redaktor" si lajmet ditore (mbledh_lajmet.nderto_diten):
rubrika me fjalë kyçe → grupim ngjarjesh → burimi i parë → përmbledhje ekstraktive.
Lajmet që ishin tashmë në faqe për ato ditë nuk humbasin: bashkohen me grupet e reja.

Përdorimi:
  python scripts/mbush_arkiven.py --nga 2026-10-10                 # nga 10 tetori deri dje
  python scripts/mbush_arkiven.py --nga 2026-10-10 --deri 2026-10-31
  python scripts/mbush_arkiven.py --pa-shkarkim --nga 2026-11-29   # rindërto vetëm nga pishina ekzistuese
  python scripts/mbush_arkiven.py --nga 2026-10-10 --prove         # trego sa do gjente, pa shkruar
"""

import argparse
import sys
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

import feedparser
import requests

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import mbledh_lajmet as R   # ripërdorim gjithë "redaktorin" e skriptit ditor

PAUZA = 0.6          # sekonda mes kërkesave: sjellje e mirë ndaj serverave të mediave
MAX_FAQE_RSS = 1500   # siguri: s'shkojmë më thellë se kaq faqe feed-i për një media


def merr(url: str, **params):
    return requests.get(url, params=params, headers=R.KOKAT_HTTP, timeout=30)


# ---------------------------------------------------------------------------
# RRUGA 1: WordPress REST API
# ---------------------------------------------------------------------------
def kategorite_wp(baza: str) -> dict:
    """{id: emri} i kategorive, që lajmi të ketë kategoritë si në RSS (p.sh. 'Sport', 'VIP')."""
    emrat = {}
    for faqja in range(1, 6):
        p = merr(f"{baza}/wp-json/wp/v2/categories", per_page=100, page=faqja, _fields="id,name")
        if p.status_code != 200 or not p.json():
            break
        emrat.update({k["id"]: R.pastro_html(k["name"]) for k in p.json()})
    return emrat


def nga_wp_api(burimi: dict, nga: date, deri: date) -> list | None:
    """Kthen artikujt e periudhës, ose None nëse media nuk e ka API-në të hapur."""
    pjeset = urlsplit(burimi["rss"])
    baza = f"{pjeset.scheme}://{pjeset.netloc}"
    try:
        prova = merr(f"{baza}/wp-json/wp/v2/posts", per_page=1, _fields="id")
        if prova.status_code != 200 or not isinstance(prova.json(), list):
            return None
    except Exception:
        return None

    kategorite = kategorite_wp(baza)
    artikujt, faqja = [], 1
    # Zgjerojmë periudhën me një ditë në çdo anë: API-ja punon me orën e serverit, ne me orën e Tiranës.
    while True:
        p = merr(f"{baza}/wp-json/wp/v2/posts",
                 after=f"{nga - timedelta(days=1)}T00:00:00", before=f"{deri + timedelta(days=2)}T00:00:00",
                 per_page=100, page=faqja, orderby="date", order="asc",
                 _fields="date_gmt,link,title,excerpt,content,categories")
        if p.status_code != 200:
            break                                    # 400 = s'ka më faqe
        te_dhenat = p.json()
        if not te_dhenat:
            break
        for a in te_dhenat:
            kur = datetime.fromisoformat(a["date_gmt"]).replace(tzinfo=timezone.utc).astimezone(R.ZONA)
            teksti = R.pastro_html(a.get("content", {}).get("rendered", ""))
            if len(teksti) < 80:
                teksti = R.pastro_html(a.get("excerpt", {}).get("rendered", ""))
            artikujt.append({
                "titulli": R.pastro_html(a["title"]["rendered"]),
                "teksti": teksti[:4000],
                "kategorite": [kategorite.get(i, "") for i in a.get("categories", [])],
                "url": a["link"], "burimi": burimi["emri"], "vendi": burimi["vendi"],
                "publikuar": kur.isoformat(),
            })
        print(f"  {burimi['emri']}: API faqja {faqja} → {len(artikujt)} artikuj")
        if faqja >= int(p.headers.get("X-WP-TotalPages", faqja)):
            break
        faqja += 1
        time.sleep(PAUZA)
    return artikujt


# ---------------------------------------------------------------------------
# RRUGA 2: RSS i faqosur (?paged=N)
# ---------------------------------------------------------------------------
def nga_rss_i_faqosur(burimi: dict, nga: date) -> list:
    artikujt = []
    ndaresi = "&" if "?" in burimi["rss"] else "?"
    for faqja in range(1, MAX_FAQE_RSS + 1):
        url = burimi["rss"] if faqja == 1 else f"{burimi['rss']}{ndaresi}paged={faqja}"
        try:
            p = merr(url)
            if p.status_code != 200:
                break
        except Exception:
            break
        feed = feedparser.parse(p.content)
        if not feed.entries:
            break
        me_i_vjetri = None
        for h in feed.entries:
            kur = R.data_e_artikullit(h)
            if not kur or not h.get("link"):
                continue
            me_i_vjetri = min(me_i_vjetri or kur, kur)
            teksti = R.pastro_html(h.content[0].get("value", "")) if h.get("content") else ""
            if len(teksti) < 80:
                teksti = R.pastro_html(h.get("summary", ""))
            artikujt.append({
                "titulli": R.pastro_html(h.get("title", "")), "teksti": teksti[:4000],
                "kategorite": [t.get("term", "") for t in h.get("tags", [])],
                "url": h["link"], "burimi": burimi["emri"], "vendi": burimi["vendi"],
                "publikuar": kur.isoformat(),
            })
        if faqja % 10 == 0:
            print(f"  {burimi['emri']}: RSS faqja {faqja}, deri te {me_i_vjetri:%Y-%m-%d}")
        if me_i_vjetri and me_i_vjetri.date() < nga:
            break
        time.sleep(PAUZA)
    return artikujt


# ---------------------------------------------------------------------------
# PROGRAMI KRYESOR
# ---------------------------------------------------------------------------
def main() -> int:
    dje = datetime.now(R.ZONA).date() - timedelta(days=1)
    ap = argparse.ArgumentParser(description="Mbush arkivën e lajmeve për një periudhë të kaluar.")
    ap.add_argument("--nga", required=True, type=date.fromisoformat, help="data e parë, p.sh. 2026-10-10")
    ap.add_argument("--deri", type=date.fromisoformat, default=dje, help="data e fundit (parazgjedhur: dje)")
    ap.add_argument("--pa-shkarkim", action="store_true", help="përdor vetëm data/kandidatet.json")
    ap.add_argument("--prove", action="store_true", help="mos shkruaj asgjë")
    args = ap.parse_args()

    konf = R.lexo_json(R.SKEDAR_BURIMET, None)
    konf_rubrikat = R.lexo_json(R.SKEDAR_RUBRIKAT, None)
    rregullat = konf["rregullat"]
    pishina = R.lexo_json(R.SKEDAR_KANDIDATET, [])

    if not args.pa_shkarkim:
        for burimi in konf["burimet"]:
            if not burimi.get("aktiv", True):
                continue
            print(f"→ {burimi['emri']}")
            artikujt = nga_wp_api(burimi, args.nga, args.deri)
            if artikujt is None:
                print("  API e mbyllur, kaloj te RSS i faqosur")
                artikujt = nga_rss_i_faqosur(burimi, args.nga)
            pishina += artikujt
            print(f"  gjithsej {len(artikujt)} artikuj")

    # Heqim përsëritjet e URL-ve (i njëjti artikull nga API dhe nga pishina)
    pa_perseritje = {}
    for k in pishina:
        pa_perseritje.setdefault(R.normalizo_url(k["url"]), k)
    pishina = list(pa_perseritje.values())

    publikuara = R.lexo_te_gjitha_lajmet()
    ditet = [args.nga + timedelta(days=i) for i in range((args.deri - args.nga).days + 1)]
    for dita in ditet:
        d = dita.isoformat()
        ekzistuesit = [l for l in publikuara if l["data"] == d]
        te_tjerat = [l for l in publikuara if l["data"] != d]
        te_rejat = R.nderto_diten(dita, pishina, te_tjerat, rregullat, konf_rubrikat, ekzistuesit)
        publikuara = te_tjerat + te_rejat
        artikuj = sum(l.get("mbulimi", 1) for l in te_rejat)
        print(f"{d}: {len(ekzistuesit):3} më parë → {len(te_rejat):3} ngjarje ({artikuj} artikuj)")

    if args.prove:
        return 0
    sot = datetime.now(R.ZONA).date()
    R.ruaj_te_gjitha(publikuara, rregullat, sot)
    R.shkruaj_sot(pishina, publikuara, rregullat, konf_rubrikat, sot)
    meta = R.lexo_json(R.SKEDAR_META, {"aktiv": True})
    if not meta.get("fundit") or meta["fundit"] < args.deri.isoformat():
        meta["fundit"] = args.deri.isoformat()
    meta["perditesuar"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    R.shkruaj_json(R.SKEDAR_META, meta)
    # Pishina ruan vetëm 7 ditët e fundit, si gjithmonë
    kufiri = (sot - timedelta(days=R.DITE_NE_PISHINE)).isoformat()
    R.shkruaj_json(R.SKEDAR_KANDIDATET, R.pastro_per_ruajtje([k for k in pishina if k["publikuar"][:10] >= kufiri]))
    print("Arkiva u përditësua.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
