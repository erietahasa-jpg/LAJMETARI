#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mbledh_lajmet.py — "Redaktori" i portalit Lajmëtari AL·KS, pa inteligjencë artificiale.

ÇFARË BËN KY SKRIPT (në rend):
  1. Lexon konfigurimin (config/burimet.json, config/rubrikat.json) dhe gjendjen (data/meta.json).
  2. Shkarkon feed-et RSS të mediave dhe i ruan artikujt e rinj në një "pishinë" kandidatësh
     (data/kandidatet.json). Pishina duhet sepse RSS-ja mban vetëm 10–50 artikujt e fundit:
     nëse skripti punon disa herë në ditë, nuk humbet asnjë lajm të ditës.
  3. Për çdo ditë që ka përfunduar dhe ende s'është publikuar (pas "fundit" deri dje):
     - u cakton rubrikën me fjalë kyçe (config/rubrikat.json) dhe heq lajmet e përjashtuara;
     - GRUPON artikujt që flasin për të njëjtën ngjarje (URL, ngjashmëri titujsh, rrënjë fjalësh);
     - brenda grupit, artikulli me orën më të hershme në RSS është BURIMI I PARË;
     - në modalitetin "plote" publikon çdo ngjarje; në "perzgjedhur" zbaton kuotat e vjetra.
  4. Për çdo lajm krijon përmbledhjen me një algoritëm klasik "ekstraktiv": zgjedh 1–2 fjalitë
     më përfaqësuese nga teksti i vetë burimit (nuk shpik asgjë, nuk rishkruan asgjë).
  5. Shkruan data/lajme.json (7 ditët e fundit), data/arkiva/AAAA-MM.json (gjithçka),
     data/sot.json (lajmet "Live" të ditës që vazhdon), data/statistika.json dhe data/meta.json.

Përdorimi:
  python scripts/mbledh_lajmet.py            # ekzekutim normal
  python scripts/mbledh_lajmet.py --prove    # provë: tregon çfarë do bënte, pa shkruar asgjë
  python scripts/mbledh_lajmet.py --pa-shkarkim   # pa lexuar RSS, vetëm nga pishina ekzistuese
"""

# ---------------------------------------------------------------------------
# IMPORTET
# ---------------------------------------------------------------------------
import argparse            # lexon opsionet e linjës së komandës (p.sh. --prove)
import html                # kthen &amp; në &, &euml; në ë etj.
import json                # lexon/shkruan skedarët JSON
import re                  # shprehje të rregullta për pastrimin e tekstit
import sys                 # për mesazhet e gabimit dhe kodin e daljes
import unicodedata         # heq shenjat diakritike (ë→e, ç→c) për krahasime
from collections import Counter          # numëron fjalët për algoritmin e përmbledhjes
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher      # mat ngjashmërinë e dy titujve (për dublikatat)
from pathlib import Path                 # punë e thjeshtë me shtigjet e skedarëve
from zoneinfo import ZoneInfo            # ora e Tiranës (merr parasysh edhe orën verore)

import feedparser          # biblioteka që lexon RSS/Atom, edhe kur feed-i ka gabime të vogla
import requests            # shkarkon feed-et nga interneti

# ---------------------------------------------------------------------------
# KONSTANTET: shtigjet e skedarëve dhe parametrat e përgjithshëm
# ---------------------------------------------------------------------------
RRENJA = Path(__file__).resolve().parent.parent      # dosja kryesore e projektit
SKEDAR_BURIMET = RRENJA / "config" / "burimet.json"   # lista e mediave dhe rregullat
SKEDAR_RUBRIKAT = RRENJA / "config" / "rubrikat.json" # fjalët kyçe për rubrikat
SKEDAR_LAJMET = RRENJA / "data" / "lajme.json"        # lajmet e publikuara (i lexon faqja)
SKEDAR_META = RRENJA / "data" / "meta.json"           # gjendja: aktiv, fundit
SKEDAR_KANDIDATET = RRENJA / "data" / "kandidatet.json"  # pishina e artikujve të mbledhur

ZONA = ZoneInfo("Europe/Tirane")   # të gjitha datat llogariten sipas orës së Tiranës
DITE_NE_PISHINE = 7                # kandidatët më të vjetër se kaq ditë fshihen
PRAGU_NGJASHMERISE = 0.72          # mbi këtë ngjashmëri, dy tituj quhen e njëjta ngjarje
PRAGU_FJALEVE_TE_PERBASHKETA = 0.55  # ose kur ndajnë kaq pjesë të fjalëve kryesore

# Identifikohemi me emër të ndershëm robotin; disa faqe refuzojnë kërkesat pa User-Agent.
KOKAT_HTTP = {"User-Agent": "LajmetariALKS/1.0 (+lexues RSS per portal lajmesh)"}

# Fjalë shumë të zakonshme shqip që nuk tregojnë asgjë për temën e lajmit.
# Përjashtohen nga numërimi i fjalëve (përmbledhja) dhe nga krahasimi i titujve (dublikatat).
FJALE_BOSHE = set("""
e i te të ne në me më nga per për dhe por se si qe që ka kane kanë ishte jane janë do u
nje një kjo ky keto këto ato ai ajo ju ne na ma mu cfare çfarë edhe apo ose pas para mbi
nen nën deri tek te sot dje nesër neser shume shumë pak vetem vetëm tij saj tyre tona juaj
sipas gjate gjatë kur ku kush cili cila ndaj prej per mes rreth duke qene qenë eshte është
""".split())


# ---------------------------------------------------------------------------
# FUNKSIONE NDIHMËSE PËR SKEDARËT
# ---------------------------------------------------------------------------
def lexo_json(shtegu: Path, parazgjedhur):
    """Lexon një skedar JSON; nëse nuk ekziston ende, kthen vlerën parazgjedhur."""
    if not shtegu.exists():
        return parazgjedhur
    with shtegu.open(encoding="utf-8") as f:
        return json.load(f)


def shkruaj_json(shtegu: Path, te_dhenat) -> None:
    """Shkruan JSON me shkronja shqipe të lexueshme (ensure_ascii=False) dhe me formatim të rregullt."""
    shtegu.parent.mkdir(parents=True, exist_ok=True)
    with shtegu.open("w", encoding="utf-8") as f:
        json.dump(te_dhenat, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ---------------------------------------------------------------------------
# PASTRIMI DHE NORMALIZIMI I TEKSTIT
# ---------------------------------------------------------------------------
def pastro_html(teksti: str) -> str:
    """Heq etiketat HTML, fjalitë e shtuara automatikisht nga WordPress dhe hapësirat e tepërta."""
    if not teksti:
        return ""
    teksti = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", teksti, flags=re.S | re.I)  # heq kodin
    teksti = re.sub(r"<[^>]+>", " ", teksti)            # heq çdo etiketë <...>
    teksti = html.unescape(teksti)                        # &euml; → ë
    teksti = re.sub(r"The post .*? appeared first on .*?\.?$", "", teksti.strip())  # fjali e WordPress-it
    teksti = re.sub(r"\[(…|\.\.\.|&#8230;)\]", "", teksti)  # heq "[…]" në fund të përshkrimit
    return re.sub(r"\s+", " ", teksti).strip()           # bashkon hapësirat e shumta në një


def normalizo(teksti: str) -> str:
    """Kthen tekstin në formë krahasimi: shkronja të vogla, pa ë/ç, pa shenja pikësimi."""
    teksti = unicodedata.normalize("NFKD", teksti.lower())
    teksti = "".join(c for c in teksti if not unicodedata.combining(c))  # ë → e, ç → c
    teksti = re.sub(r"[^a-z0-9\- ]+", " ", teksti)
    return re.sub(r"\s+", " ", teksti).strip()


def fjalet_kryesore(teksti: str) -> set:
    """Fjalët me kuptim të një titulli (pa fjalët boshe), për të krahasuar dy lajme."""
    return {w for w in normalizo(teksti).split() if len(w) > 2 and w not in FJALE_BOSHE}


def normalizo_url(url: str) -> str:
    """Heq parametrat e gjurmimit (?utm_...) dhe '/' në fund, që i njëjti artikull të njihet si i tillë."""
    url = url.split("#")[0].split("?")[0].strip()
    return url.rstrip("/").replace("http://", "https://")


# ---------------------------------------------------------------------------
# PËRMBLEDHJA EKSTRAKTIVE (pa AI)
# ---------------------------------------------------------------------------
def ndaj_ne_fjali(teksti: str) -> list:
    """Ndan tekstin në fjali sipas pikës, pikëpyetjes dhe pikëçuditjes të ndjekura nga shkronjë e madhe."""
    copat = re.split(r"(?<=[.!?…])\s+(?=[A-ZÇËÁ-Ž\"„“«])", teksti)
    return [c.strip() for c in copat if len(c.strip()) > 25]   # hedh copat shumë të shkurtra


def permbledh(teksti: str, nr_fjali: int, max_karaktere: int) -> str:
    """
    Algoritëm klasik i përmbledhjes ekstraktive (frekuenca e fjalëve), pa AI:
      - numëron sa herë shfaqet çdo fjalë me kuptim në gjithë tekstin;
      - çdo fjali merr pikë = mesatarja e frekuencave të fjalëve të saj;
      - fjalia e parë merr një bonus, sepse në lajme fakti kryesor zakonisht jepet në krye;
      - zgjidhen 'nr_fjali' fjalitë me pikë më të larta dhe shfaqen në rendin origjinal.
    Rezultati përbëhet vetëm nga fjali të vetë burimit, prandaj nuk shpik asnjë fakt.
    """
    fjalite = ndaj_ne_fjali(teksti)
    if not fjalite:                       # teksti shumë i shkurtër: e marrim siç është
        return shkurto(teksti, max_karaktere)
    if len(fjalite) <= nr_fjali:
        return shkurto(" ".join(fjalite), max_karaktere)

    frekuencat = Counter(w for w in normalizo(teksti).split() if w not in FJALE_BOSHE and len(w) > 2)
    pikët = []
    for i, fjalia in enumerate(fjalite):
        fjalet = [w for w in normalizo(fjalia).split() if w in frekuencat]
        pike = sum(frekuencat[w] for w in fjalet) / (len(fjalet) or 1)
        if i == 0:
            pike *= 1.5                   # bonusi i "fjalisë hyrëse" të lajmit
        pikët.append((pike, i))

    zgjedhura = sorted(i for _, i in sorted(pikët, reverse=True)[:nr_fjali])  # rendi origjinal
    return shkurto(" ".join(fjalite[i] for i in zgjedhura), max_karaktere)


def shkurto(teksti: str, max_karaktere: int) -> str:
    """Pret tekstin në kufirin e një fjale dhe shton '…' nëse e kalon gjatësinë e lejuar."""
    teksti = re.sub(r"(\.{3}|…)+$", "…", teksti.strip())       # "......" → "…"
    if len(teksti) <= max_karaktere:
        return teksti
    return teksti[:max_karaktere].rsplit(" ", 1)[0].rstrip(",;:–-.… ") + "…"


# ---------------------------------------------------------------------------
# KLASIFIKIMI NË RUBRIKA DHE FILTRI I PËRJASHTIMEVE (me fjalë kyçe)
# ---------------------------------------------------------------------------
def gjej_rubriken(titulli: str, kategorite_rss: list, teksti: str, konf_rubrikat: dict) -> str:
    """
    Jep pikë për çdo rubrikë sipas fjalëve kyçe që gjen:
      titulli dhe kategoritë e RSS-së ×3 (janë më të sakta), teksti ×1.
    Fjala kyçe duhet të jetë fillim fjale (" polic" kap "policia", jo "apolicor").
    Nëse asnjë rubrikë s'merr pikë, përdoret rubrika parazgjedhur.
    """
    burime = [
        (" " + normalizo(titulli) + " ", 3),
        (" " + normalizo(" ".join(kategorite_rss)) + " ", 3),
        (" " + normalizo(teksti[:1500]) + " ", 1),
    ]

    # 1) Rubrikat e veçanta (Horoskop, Rozë) kanë përparësi, por kontrollohen vetëm te titulli
    #    dhe kategoritë e RSS-së (burime[:2]), jo te teksti, për të shmangur gabimet.
    for rubrika, fjalet in konf_rubrikat.get("rubrikat_e_vecanta", {}).items():
        if rubrika.startswith("_"):
            continue                                # kapërcen fushën "_shpjegim"
        for fjala in fjalet:
            kerko = " " + normalizo(fjala)
            if any(kerko in vendi for vendi, _ in burime[:2]):
                return rubrika

    # 2) Rubrikat e zakonshme: fiton ajo me më shumë pikë
    pike = Counter()
    for rubrika, fjalet in konf_rubrikat["rubrikat"].items():
        for fjala in fjalet:
            kerko = " " + normalizo(fjala) + (" " if fjala.endswith(" ") else "")
            for vendi_ku_kerkojme, pesha in burime:
                if kerko in vendi_ku_kerkojme:
                    pike[rubrika] += pesha
    return pike.most_common(1)[0][0] if pike else konf_rubrikat["parazgjedhur"]


def duhet_perjashtuar(titulli: str, konf_rubrikat: dict) -> bool:
    """True nëse titulli ka një nga fjalët e ndaluara (horoskop, moti, VIP...)."""
    t = " " + normalizo(titulli) + " "
    return any(" " + normalizo(f) in t for f in konf_rubrikat["perjashto"]["fjalet"])


# ---------------------------------------------------------------------------
# DUBLIKATAT
# ---------------------------------------------------------------------------
def eshte_dublikate(kandidati: dict, te_tjeret: list) -> bool:
    """
    Kontrollon nëse kandidati është i njëjti artikull ose e njëjta ngjarje me një lajm tjetër:
      - i njëjti URL (pas normalizimit);
      - tituj shumë të ngjashëm (SequenceMatcher ≥ prag);
      - ose shumë fjalë kryesore të përbashkëta (ngjarja e njëjtë nga një media tjetër).
    """
    url = normalizo_url(kandidati["url"])
    titull_n = normalizo(kandidati["titulli"])
    fjalet = fjalet_kryesore(kandidati["titulli"])
    for tjetri in te_tjeret:
        if normalizo_url(tjetri["url"]) == url:
            return True
        if SequenceMatcher(None, titull_n, normalizo(tjetri["titulli"])).ratio() >= PRAGU_NGJASHMERISE:
            return True
        fjalet_tjera = fjalet_kryesore(tjetri["titulli"])
        if fjalet and fjalet_tjera:
            perbashket = len(fjalet & fjalet_tjera) / min(len(fjalet), len(fjalet_tjera))
            if perbashket >= PRAGU_FJALEVE_TE_PERBASHKETA and len(fjalet & fjalet_tjera) >= 3:
                return True
    return False


# ---------------------------------------------------------------------------
# SHKARKIMI I FEED-EVE DHE MBUSHJA E PISHINËS
# ---------------------------------------------------------------------------
def shkarko_feed(url: str):
    """Shkarkon një feed RSS dhe e kthen të lexuar nga feedparser. Ngre gabim nëse faqja s'përgjigjet."""
    pergjigja = requests.get(url, headers=KOKAT_HTTP, timeout=25)
    pergjigja.raise_for_status()                    # 403, 404, 500... → gabim
    return feedparser.parse(pergjigja.content)


def data_e_artikullit(hyrja) -> datetime | None:
    """Merr datën e publikimit nga RSS (UTC) dhe e kthen në orën e Tiranës."""
    koha = hyrja.get("published_parsed") or hyrja.get("updated_parsed")
    if not koha:
        return None                                 # pa datë → s'mund ta vendosim në ditë
    return datetime(*koha[:6], tzinfo=timezone.utc).astimezone(ZONA)


MAX_FAQE_PER_EKZEKUTIM = 15   # sa faqe të vjetra të feed-it lexohen për të mbyllur "vrimat"


def hyrje_ne_kandidat(hyrja, burimi: dict) -> dict | None:
    """Kthen një <item> të RSS-së në kandidat të pishinës (ose None nëse s'ka link/datë)."""
    url = hyrja.get("link", "")
    data_pub = data_e_artikullit(hyrja)
    if not url or not data_pub:
        return None
    # Teksti i plotë (content:encoded) është më i mirë për përmbledhje se përshkrimi i shkurtër.
    teksti = ""
    if hyrja.get("content"):
        teksti = pastro_html(hyrja.content[0].get("value", ""))
    if len(teksti) < 80:
        teksti = pastro_html(hyrja.get("summary", ""))
    return {
        "titulli": pastro_html(hyrja.get("title", "")),
        "teksti": teksti[:4000],            # ruajmë vetëm sa duhet për përmbledhjen
        "kategorite": [t.get("term", "") for t in hyrja.get("tags", [])],
        "url": url,
        "burimi": burimi["emri"],
        "vendi": burimi["vendi"],
        "publikuar": data_pub.isoformat(),
    }


def mblidh_kandidatet(burimet: list, pishina: list, raport: dict) -> list:
    """
    Shkarkon çdo feed aktiv dhe shton në pishinë artikujt që nuk janë aty ende.

    SINKRONIZIMI PA VRIMA: një feed ka zakonisht vetëm 10 artikujt e fundit, ndërsa një media e
    madhe publikon 10 artikuj në më pak se një orë. Nëse të gjithë artikujt e faqes janë të rinj,
    do të thotë që mes dy ekzekutimeve kanë dalë më shumë lajme se sa mban feed-i. Atëherë lexojmë
    edhe faqet e vjetra të feed-it (WordPress: ?paged=2, 3, …) derisa të takojmë një artikull që
    e kemi tashmë, ose të kalojmë 2 ditë prapa. Kështu asnjë lajm nuk humbet.
    """
    url_ekzistuese = {normalizo_url(k["url"]) for k in pishina}
    kufiri = datetime.now(ZONA) - timedelta(days=2)
    for burimi in burimet:
        if not burimi.get("aktiv", True):
            continue                                # media e çaktivizuar në konfigurim
        te_rinj = 0
        ndaresi = "&" if "?" in burimi["rss"] else "?"
        for faqja in range(1, MAX_FAQE_PER_EKZEKUTIM + 1):
            url_feed = burimi["rss"] if faqja == 1 else f"{burimi['rss']}{ndaresi}paged={faqja}"
            try:
                feed = shkarko_feed(url_feed)
            except Exception as gabim:              # faqja s'u hap: e shënojmë dhe vazhdojmë
                if faqja == 1:
                    raport["probleme"].append(f"{burimi['emri']}: feed-i nuk u hap ({type(gabim).__name__})")
                break
            u_takua_i_njohur, me_i_vjetri = False, None
            for hyrja in feed.entries:
                k = hyrje_ne_kandidat(hyrja, burimi)
                if not k:
                    continue
                me_i_vjetri = min(me_i_vjetri or k["publikuar"], k["publikuar"])
                if normalizo_url(k["url"]) in url_ekzistuese:
                    u_takua_i_njohur = True
                    continue
                pishina.append(k)
                url_ekzistuese.add(normalizo_url(k["url"]))
                te_rinj += 1
            if (not feed.entries or u_takua_i_njohur or not me_i_vjetri
                    or datetime.fromisoformat(me_i_vjetri) < kufiri):
                break                               # vrima u mbyll: s'ka nevojë për faqe të tjera
        raport["feed"][burimi["emri"]] = te_rinj
    return pishina


# ---------------------------------------------------------------------------
# GRUPIMI I NGJARJEVE DHE ZBULIMI I BURIMIT TË PARË
# ---------------------------------------------------------------------------
# Ideja: e njëjta ngjarje del në disa media brenda pak orësh. Në vend që t'i hedhim
# kopjet (si më parë), i bashkojmë në një "grup ngjarjeje". Grupi:
#   - shfaqet si NJË lajm (pa dublikata në faqe);
#   - ka si "burim kryesor" median që e publikoi të PARËN (pubDate më e hershme në RSS);
#   - ruan edhe mediat e tjera, me orën dhe vonesën në minuta ("Edhe te: …");
#   - "mbulimi" = sa media të ndryshme e raportuan; sa më i madh, aq më e rëndësishme ngjarja.

PRAGU_RIPUBLIKIMIT = 0.85   # ditë të ndryshme: titull pothuajse identik = i njëjti artikull i ripublikuar


def rrenjet(teksti: str) -> set:
    """
    "Rrënjët" e fjalëve: 5 shkronjat e para të çdo fjale me kuptim.
    Shqipja është gjuhë me shumë mbaresa (përplas / përplasi / përplaset, Kinë / Kinës),
    ndaj krahasimi i fjalëve të plota humbet shumë përputhje. Prerja në 5 shkronja është
    një "stemming" i thjeshtë që i bashkon format e së njëjtës fjalë.
    """
    return {w[:5] for w in normalizo(teksti).split() if len(w) > 2 and w not in FJALE_BOSHE and not w.isdigit()}


def _shenjat(k: dict) -> dict:
    """Llogarit një herë (dhe ruan në kandidat) "shenjat e gishtave" që përdoren për krahasim."""
    if "_n" not in k:
        k["_n"] = normalizo(k["titulli"])                                  # titulli i normalizuar
        k["_f"] = fjalet_kryesore(k["titulli"])                            # fjalët kryesore të titullit
        k["_u"] = normalizo_url(k["url"])                                  # URL pa ?utm_...
        k["_r"] = rrenjet(k["titulli"])                                    # rrënjët e titullit
        k["_t"] = rrenjet(k["titulli"] + " " + k.get("teksti", k.get("permbledhja", ""))[:400])  # titull + hyrje
        k["_d"] = set(re.findall(r"\d+", k["_n"]))                          # numrat (26 viktima, 13 ushtarë…)
        k["_m"] = datetime.fromisoformat(k["publikuar"]).timestamp() / 60 if k.get("publikuar") else 0  # minutat
    return k


def jane_e_njejta_ngjarje(a: dict, b: dict) -> bool:
    """
    PROVA E RREPTË (njësoj si eshte_dublikate):
      1. i njëjti URL;
      2. tituj shumë të ngjashëm: SequenceMatcher(ratio) ≥ 0.72;
      3. ≥ 55% e fjalëve kryesore të titullit më të shkurtër dhe të paktën 3 fjalë të përbashkëta.
    Para provës 2 bëjmë një filtër të shpejtë: pa asnjë fjalë të përbashkët s'ka nevojë të llogarisim.
    """
    a, b = _shenjat(a), _shenjat(b)
    if a["_u"] == b["_u"]:
        return True
    te_perbashketa = a["_f"] & b["_f"]
    if not te_perbashketa:
        return False
    if SequenceMatcher(None, a["_n"], b["_n"]).ratio() >= PRAGU_NGJASHMERISE:
        return True
    raporti = len(te_perbashketa) / min(len(a["_f"]), len(b["_f"]))
    return raporti >= PRAGU_FJALEVE_TE_PERBASHKETA and len(te_perbashketa) >= 3


def jane_e_njejta_ngjarje_e_lirshme(a: dict, b: dict) -> bool:
    """
    PROVA E LIRSHME, për tituj që e thonë të njëjtën gjë me fjalë të ndryshme
    ("Tragjedi në Kinë, 26 të vdekur…" / "Shpërthen në flakë një kamion në Kinë, 26 viktima").
    Vlen vetëm për artikuj brenda 12 orëve nga njëri-tjetri dhe përdoret vetëm kundrejt
    burimit të parë të grupit (jo kundrejt çdo anëtari), që grupet të mos "zinxhirohen".
      A. ≥ 3 rrënjë të përbashkëta në tituj dhe ≥ 40% e titullit më të shkurtër;
      B. ≥ 2 rrënjë në tituj dhe ≥ 35% e rrënjëve të titullit + hyrjes së tekstit;
      C. ≥ 2 rrënjë në tituj + i njëjti numër në titull (26, 13, 45-vjeçari) + ≥ 20% në tekst.
    """
    a, b = _shenjat(a), _shenjat(b)
    if abs(a["_m"] - b["_m"]) > 12 * 60:
        return False
    t = a["_r"] & b["_r"]
    if len(t) < 2:
        return False
    if len(t) >= 3 and len(t) / min(len(a["_r"]), len(b["_r"])) >= 0.40:
        return True
    tx = len(a["_t"] & b["_t"]) / max(1, min(len(a["_t"]), len(b["_t"])))
    return tx >= 0.35 or (bool(a["_d"] & b["_d"]) and tx >= 0.20)


def grupo_ngjarjet(kandidatet: list) -> list:
    """
    Algoritmi i grupimit (clustering) në një kalim:
      1. renditim artikujt sipas orës së publikimit, nga më i hershmi;
      2. çdo artikull krahasohet me grupet ekzistuese: hyn në grup nëse kalon PROVËN E RREPTË me
         ndonjë anëtar, ose PROVËN E LIRSHME me burimin e parë të grupit;
      3. përndryshe hap grup të ri.
    Meqë radha është kronologjike, anëtari i parë i çdo grupi është gjithmonë BURIMI I PARË.
    Në barazi ore (e njëjta minutë) fiton media sipas rendit alfabetik, që rezultati të jetë i përsëritshëm.
    """
    # Indeksi i kundërt: fjalë/rrënjë → grupet ku shfaqet. Një artikull krahasohet vetëm me grupet
    # me të cilat ndan të paktën një fjalë (të dyja provat e kërkojnë këtë), jo me të gjitha:
    # kështu edhe një ditë me 800 artikuj grupohet në pak sekonda.
    grupet, indeksi = [], {}
    for k in sorted(kandidatet, key=lambda k: (k["publikuar"], k["burimi"])):
        _shenjat(k)
        celesat = k["_r"] | k["_f"]
        mundshmet = sorted({i for c in celesat for i in indeksi.get(c, ())})
        vendi = next((i for i in mundshmet
                      if jane_e_njejta_ngjarje_e_lirshme(k, grupet[i][0])
                      or any(jane_e_njejta_ngjarje(k, m) for m in grupet[i])), None)
        if vendi is None:
            vendi = len(grupet)
            grupet.append([k])
        else:
            grupet[vendi].append(k)
        for c in celesat:
            indeksi.setdefault(c, set()).add(vendi)
    return grupet


def rubrika_e_grupit(grupi: list, vecanta: dict) -> str:
    """Rubrika me më shumë "vota" mes anëtarëve; në barazi fiton ajo e burimit të parë."""
    votat = Counter(k["rubrika"] for k in grupi)
    me_e_mira = max(votat.values())
    if votat[grupi[0]["rubrika"]] == me_e_mira:
        return grupi[0]["rubrika"]
    return votat.most_common(1)[0][0]


def minuta_mes(a: str, b: str) -> int:
    """Minutat nga koha ISO 'a' te koha ISO 'b'."""
    return int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() // 60)


def lajm_nga_grupi(grupi: list, doc_id: str, rregullat: dict) -> dict:
    """Kthen një grup ngjarjeje në lajmin që shfaq faqja."""
    lideri = grupi[0]
    # Përmbledhja merret nga burimi i parë; vetëm nëse feed-i i tij jep shumë pak tekst
    # përdorim anëtarin me tekstin më të gjatë (gjithmonë fjali të vetë mediave).
    burimi_i_tekstit = lideri if len(lideri["teksti"]) >= 120 else max(grupi, key=lambda k: len(k["teksti"]))
    lajmi = nderto_lajmin(dict(lideri, teksti=burimi_i_tekstit["teksti"]), doc_id, rregullat)
    lajmi["ora"] = lideri["publikuar"][11:16]
    lajmi["publikuar"] = lideri["publikuar"]
    lajmi["mbulimi"] = len({k["burimi"] for k in grupi})
    lajmi["burimet_e_tjera"] = [
        {"burimi": k["burimi"], "url": k["url"], "ora": k["publikuar"][11:16],
         "vonesa_min": minuta_mes(lideri["publikuar"], k["publikuar"])}
        for k in grupi[1:]
    ]
    if len({k["vendi"] for k in grupi}) > 1:
        lajmi["vendet"] = sorted({k["vendi"] for k in grupi})
    return lajmi


def nderto_diten(dita: date, pishina: list, publikuara: list, rregullat: dict, konf_rubrikat: dict,
                 ekzistuesit: list | None = None) -> list:
    """
    Ndërton të gjitha lajmet e një dite:
      1. merr artikujt e pishinës të publikuar atë ditë (ora e Tiranës);
      2. heq lajmet e përjashtuara (moti, kuizet…) dhe artikujt që janë publikuar në ditë të tjera;
      3. u cakton rubrikën me fjalë kyçe dhe i grupon në ngjarje (burimi i parë = lideri);
      4. në modalitetin "plote" publikohen TË GJITHA ngjarjet; në "perzgjedhur" zbatohen kuotat e vjetra;
      5. lajmet që ishin tashmë në faqe për këtë ditë ("ekzistuesit") ruhen: nëse përputhen me një
         grup, shtohen si burim i tij; përndryshe mbeten si lajme më vete.
    """
    dita_str = dita.isoformat()
    vecanta = {r: v for r, v in rregullat.get("rubrikat_e_vecanta", {}).items() if not r.startswith("_")}
    url_ne_dite_te_tjera = {normalizo_url(l["url"]) for l in publikuara if l.get("data") != dita_str}
    for l in publikuara:
        if l.get("data") != dita_str:
            url_ne_dite_te_tjera.update(normalizo_url(b["url"]) for b in l.get("burimet_e_tjera", []))

    kandidatet = []
    for k in pishina:
        if k["publikuar"][:10] != dita_str or duhet_perjashtuar(k["titulli"], konf_rubrikat):
            continue
        if normalizo_url(k["url"]) in url_ne_dite_te_tjera:
            continue
        kandidatet.append(dict(k, rubrika=gjej_rubriken(k["titulli"], k["kategorite"], k["teksti"], konf_rubrikat)))

    # Grupimi bëhet veçmas për lajmet e zakonshme dhe për çdo rubrikë të veçantë,
    # që p.sh. një lajm VIP të mos bashkohet me një lajm politik.
    grupet = grupo_ngjarjet([k for k in kandidatet if k["rubrika"] not in vecanta])
    for rubrika in vecanta:
        grupet_r = grupo_ngjarjet([k for k in kandidatet if k["rubrika"] == rubrika])
        grupet += grupet_r[: vecanta[rubrika].get("max_ne_dite", 99)] if rubrika == "Horoskop" else grupet_r

    # Ripublikimet: një titull pothuajse identik me një lajm të dy ditëve të mëparshme hidhet.
    afer = [(normalizo(l["titulli"]), fjalet_kryesore(l["titulli"])) for l in publikuara
            if l.get("rubrika") != "Horoskop" and 0 < (dita - date.fromisoformat(l["data"])).days <= 2]
    def eshte_ripublikim(grupi):
        if grupi[0]["rubrika"] == "Horoskop":
            return False
        t, f = _shenjat(grupi[0])["_n"], grupi[0]["_f"]
        for tjetri, fjalet in afer:
            if len(f & fjalet) < 2:
                continue                          # filtër i shpejtë: pa fjalë të përbashkëta s'ka ripublikim
            sm = SequenceMatcher(None, t, tjetri)
            if sm.quick_ratio() >= PRAGU_RIPUBLIKIMIT and sm.ratio() >= PRAGU_RIPUBLIKIMIT:
                return True
        return False
    grupet = [g for g in grupet if not eshte_ripublikim(g)]

    for g in grupet:
        r = rubrika_e_grupit(g, vecanta)
        for k in g:
            k["rubrika"] = r

    if rregullat.get("menyra", "plote") != "plote":
        grupet = zbato_kuotat(grupet, rregullat, vecanta)

    # Renditja: ngjarjet me mbulim më të gjerë sipër, pastaj sipas orës.
    grupet.sort(key=lambda g: (-len({k["burimi"] for k in g}), g[0]["publikuar"]))

    lajmet, numeruesi = [], Counter()
    for g in grupet:
        r, v = g[0]["rubrika"], g[0]["vendi"]
        kodi = "roze" if r == "Rozë" else "horoskop" if r == "Horoskop" else ("al" if v == "Shqipëri" else "ks")
        numeruesi[kodi] += 1
        lajmet.append(lajm_nga_grupi(g, f"{dita_str}-{kodi}-{numeruesi[kodi]:02d}", rregullat))

    # Lajmet e vjetra të kësaj dite (p.sh. nga mediat që s'janë më në RSS) nuk humbasin.
    for vjeter in ekzistuesit or []:
        i_ngjashem = next((l for l in lajmet if jane_e_njejta_ngjarje(dict(vjeter), dict(l))), None)
        if i_ngjashem is None:
            kodi = "roze" if vjeter["rubrika"] == "Rozë" else "horoskop" if vjeter["rubrika"] == "Horoskop" \
                else ("al" if vjeter["vendi"] == "Shqipëri" else "ks")
            numeruesi[kodi] += 1
            lajmet.append(dict(vjeter, id=f"{dita_str}-{kodi}-{numeruesi[kodi]:02d}",
                               mbulimi=vjeter.get("mbulimi", 1)))
        elif vjeter["burimi"] != i_ngjashem["burimi"] and \
                normalizo_url(vjeter["url"]) not in {normalizo_url(b["url"]) for b in i_ngjashem["burimet_e_tjera"]}:
            i_ngjashem["burimet_e_tjera"].append({"burimi": vjeter["burimi"], "url": vjeter["url"], "ora": None})
            i_ngjashem["mbulimi"] = len({i_ngjashem["burimi"], *(b["burimi"] for b in i_ngjashem["burimet_e_tjera"])})
    return lajmet


def zbato_kuotat(grupet: list, rregullat: dict, vecanta: dict) -> list:
    """Modaliteti 'perzgjedhur': max N për vend dhe max M për media, duke preferuar ngjarjet me mbulim të gjerë."""
    grupet = sorted(grupet, key=lambda g: -len({k["burimi"] for k in g}))
    kufijte = {"Shqipëri": rregullat["max_shqiperi_ne_dite"], "Kosovë": rregullat["max_kosove_ne_dite"]}
    sa_vend, sa_media, sa_rubrike, zgjedhura = Counter(), Counter(), Counter(), []
    for g in grupet:
        l = g[0]
        if l["rubrika"] in vecanta:
            kuota = vecanta[l["rubrika"]]
            if sa_rubrike[l["rubrika"]] >= kuota["max_ne_dite"] or sa_media[(l["rubrika"], l["burimi"])] >= kuota.get("max_nga_nje_media", 1):
                continue
            sa_rubrike[l["rubrika"]] += 1
            sa_media[(l["rubrika"], l["burimi"])] += 1
        else:
            if sa_vend[l["vendi"]] >= kufijte[l["vendi"]] or sa_media[l["burimi"]] >= rregullat["max_nga_nje_media_ne_dite"]:
                continue
            sa_vend[l["vendi"]] += 1
            sa_media[l["burimi"]] += 1
        zgjedhura.append(g)
    return zgjedhura


def krijo_permbledhjen(kandidati: dict, rregullat: dict) -> str:
    """
    Zgjedh mënyrën e përmbledhjes sipas rubrikës:
      - Horoskop: vetëm fjalia hyrëse (12 paragrafët e shenjave s'përmblidhen dot me frekuencë fjalësh).
      - Të gjitha të tjerat (përfshirë Rozë): përmbledhja ekstraktive e zakonshme.
    """
    if kandidati["rubrika"] == "Horoskop":
        fjalite = ndaj_ne_fjali(kandidati["teksti"])
        if fjalite:
            return shkurto(fjalite[0], 200)
        return f"Parashikimi i ditës për 12 shenjat e zodiakut. Lexoje të plotë te {kandidati['burimi']}."
    return permbledh(kandidati["teksti"], rregullat["fjali_ne_permbledhje"],
                     rregullat["max_karaktere_permbledhje"])


def nderto_lajmin(kandidati: dict, doc_id: str, rregullat: dict) -> dict:
    """Kthen kandidatin në formatin përfundimtar që lexon faqja."""
    return {
        "id": doc_id,
        "titulli": kandidati["titulli"],          # titulli origjinal i medias (nuk rishkruhet)
        "permbledhja": krijo_permbledhjen(kandidati, rregullat),
        "vendi": kandidati["vendi"],
        "rubrika": kandidati["rubrika"],
        "data": kandidati["publikuar"][:10],
        "burimi": kandidati["burimi"],
        "url": kandidati["url"],
        "lloji": "real",
        "krijuar": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "shtuarNga": "Skripti RSS (pa AI)",
    }


# ---------------------------------------------------------------------------
# RUAJTJA: lajme.json (ditët e fundit), arkiva mujore, sot.json dhe statistikat
# ---------------------------------------------------------------------------
DOSJA_ARKIVES = RRENJA / "data" / "arkiva"
SKEDAR_SOT = RRENJA / "data" / "sot.json"
SKEDAR_STATISTIKA = RRENJA / "data" / "statistika.json"


def lexo_te_gjitha_lajmet() -> list:
    """Bashkon arkivën mujore dhe lajme.json (për rastin kur arkiva s'ekziston ende), pa përsëritje."""
    sipas_id = {}
    for skedari in sorted(DOSJA_ARKIVES.glob("20*.json")):
        for l in lexo_json(skedari, []):
            sipas_id[l["id"]] = l
    for l in lexo_json(SKEDAR_LAJMET, []):
        sipas_id.setdefault(l["id"], l)
    return list(sipas_id.values())


def rendit(lajmet: list) -> list:
    """Data më e re sipër; brenda ditës ngjarjet me mbulim më të gjerë, pastaj më të rejat."""
    return sorted(lajmet, key=lambda l: (l["data"], l.get("mbulimi", 1), l.get("ora") or ""), reverse=True)


def ruaj_te_gjitha(lajmet: list, rregullat: dict, sot: date) -> None:
    """Shkruan arkivën mujore (gjithçka), lajme.json (N ditët e fundit) dhe statistikat."""
    kufiri = (sot - timedelta(days=rregullat["mbaj_lajme_per_dite"])).isoformat()
    lajmet = rendit([l for l in lajmet if l["data"] >= kufiri])
    sipas_muajit = {}
    for l in lajmet:
        sipas_muajit.setdefault(l["data"][:7], []).append(l)
    DOSJA_ARKIVES.mkdir(parents=True, exist_ok=True)
    for vjeter in DOSJA_ARKIVES.glob("20*.json"):
        if vjeter.stem not in sipas_muajit:
            vjeter.unlink()
    for muaji, lista in sipas_muajit.items():
        shkruaj_json(DOSJA_ARKIVES / f"{muaji}.json", lista)
    shkruaj_json(DOSJA_ARKIVES / "index.json", [
        {"muaji": m, "lajme": len(v), "nga": min(l["data"] for l in v), "deri": max(l["data"] for l in v)}
        for m, v in sorted(sipas_muajit.items(), reverse=True)])

    kufiri_kryesor = (sot - timedelta(days=rregullat.get("dite_ne_skedarin_kryesor", 7))).isoformat()
    shkruaj_json(SKEDAR_LAJMET, [l for l in lajmet if l["data"] >= kufiri_kryesor])
    shkruaj_json(SKEDAR_STATISTIKA, llogarit_statistikat(lajmet, sot))


def llogarit_statistikat(lajmet: list, sot: date) -> dict:
    """
    Statistikat që shfaq faqja "Statistika":
      - për çdo media: sa artikuj, sa herë ishte E PARA në një ngjarje me ≥2 media,
        dhe vonesa mesatare (minuta) kur nuk ishte e para;
      - lajmet sipas rubrikës, sipas ditës dhe sipas orës së publikimit;
      - ngjarjet më të mbuluara të 7 ditëve të fundit.
    """
    media = {}
    def m(emri):
        return media.setdefault(emri, {"emri": emri, "artikuj": 0, "e_para": 0, "gara": 0, "vonesat": []})
    rubrikat, ditet, oret = Counter(), Counter(), Counter()
    for l in lajmet:
        ditet[l["data"]] += 1
        rubrikat[l["rubrika"]] += 1
        if l.get("ora"):
            oret[int(l["ora"][:2])] += 1
        m(l["burimi"])["artikuj"] += 1
        te_tjeret = l.get("burimet_e_tjera", [])
        if l.get("mbulimi", 1) >= 2:
            m(l["burimi"])["e_para"] += 1
            for emri in {l["burimi"], *(b["burimi"] for b in te_tjeret)}:
                m(emri)["gara"] += 1
        for b in te_tjeret:
            m(b["burimi"])["artikuj"] += 1
            if b.get("vonesa_min") is not None:
                m(b["burimi"])["vonesat"].append(b["vonesa_min"])
    for v in media.values():
        vonesat = v.pop("vonesat")
        v["vonesa_mesatare_min"] = round(sum(vonesat) / len(vonesat)) if vonesat else None
        v["perqindja_e_para"] = round(100 * v["e_para"] / v["gara"]) if v["gara"] else 0
    java = (sot - timedelta(days=7)).isoformat()
    top = sorted((l for l in lajmet if l["data"] >= java and l["rubrika"] != "Horoskop"),
                 key=lambda l: (-l.get("mbulimi", 1), l["data"]))[:10]
    return {
        "perditesuar": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gjithsej_lajme": len(lajmet),
        "gjithsej_artikuj": sum(l.get("mbulimi", 1) for l in lajmet),
        "nga": min((l["data"] for l in lajmet), default=None),
        "deri": max((l["data"] for l in lajmet), default=None),
        "media": sorted(media.values(), key=lambda v: -v["artikuj"]),
        "rubrikat": dict(rubrikat.most_common()),
        "ditet": dict(sorted(ditet.items())),
        "oret": {str(h): oret.get(h, 0) for h in range(24)},
        "ngjarjet_kryesore": [{k: l.get(k) for k in ("id", "titulli", "data", "burimi", "ora", "url", "mbulimi", "rubrika")} for l in top],
    }


def shkruaj_sot(pishina: list, publikuara: list, rregullat: dict, konf_rubrikat: dict, sot: date) -> list:
    """sot.json: lajmet e ditës që ende s'ka mbaruar, të rindërtuara në çdo ekzekutim ("Live")."""
    lajmet = nderto_diten(sot, pishina, publikuara, rregullat, konf_rubrikat)
    for l in lajmet:
        l["live"] = True
    shkruaj_json(SKEDAR_SOT, {"data": sot.isoformat(),
                              "perditesuar": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                              "lajmet": rendit(lajmet)})
    return lajmet


def pastro_per_ruajtje(pishina: list) -> list:
    """Heq fushat ndihmëse (_n, _f, _u, rubrika) para se pishina të ruhet."""
    return [{k: v for k, v in x.items() if not k.startswith("_") and k != "rubrika"} for x in pishina]


# ---------------------------------------------------------------------------
# PROGRAMI KRYESOR
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Mbledh lajmet ditore nga RSS, pa AI.")
    parser.add_argument("--prove", action="store_true", help="vetëm shfaq rezultatin, mos shkruaj skedarë")
    parser.add_argument("--pa-shkarkim", action="store_true", help="mos lexo RSS; përdor vetëm pishinën ekzistuese")
    args = parser.parse_args()

    # --- HAPI 1: konfigurimi dhe gjendja ---
    konf = lexo_json(SKEDAR_BURIMET, None)
    konf_rubrikat = lexo_json(SKEDAR_RUBRIKAT, None)
    if not konf or not konf_rubrikat:
        print("Mungon config/burimet.json ose config/rubrikat.json", file=sys.stderr)
        return 1
    rregullat = konf["rregullat"]
    meta = lexo_json(SKEDAR_META, {"aktiv": True, "fundit": None})
    if meta.get("aktiv") is False:
        print("Gjenerimi është i ndalur nga përdoruesi.")
        return 0

    publikuara = lexo_te_gjitha_lajmet()
    pishina = lexo_json(SKEDAR_KANDIDATET, [])
    raport = {"feed": {}, "probleme": [], "dite": {}}

    # --- HAPI 2: artikujt e rinj nga RSS ---
    if not args.pa_shkarkim:
        pishina = mblidh_kandidatet(konf["burimet"], pishina, raport)

    # --- HAPI 3: ditët e përfunduara që s'janë publikuar ende ---
    sot = datetime.now(ZONA).date()
    dje = sot - timedelta(days=1)
    me_e_hershmja = date.fromisoformat(rregullat["data_me_e_hershme"])
    nga = date.fromisoformat(meta["fundit"]) + timedelta(days=1) if meta.get("fundit") else dje
    nga = max(nga, me_e_hershmja, dje - timedelta(days=rregullat["max_dite_per_ekzekutim"] - 1))
    ditet = [nga + timedelta(days=i) for i in range((dje - nga).days + 1)]

    # --- HAPI 4: grupimi dhe ndërtimi i lajmeve për secilën ditë ---
    te_reja = []
    for dita in ditet:
        lajmet_e_dites = nderto_diten(dita, pishina, publikuara + te_reja, rregullat, konf_rubrikat)
        te_reja += lajmet_e_dites
        raport["dite"][dita.isoformat()] = Counter(l["vendi"] for l in lajmet_e_dites)

    if args.prove:
        for l in te_reja:
            print(f"[{l['data']} {l['ora']}] {l['mbulimi']}× {l['rubrika']:11} {l['burimi']:17} {l['titulli'][:70]}")
    else:
        if ditet:
            meta["fundit"] = ditet[-1].isoformat()
        meta["perditesuar"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        te_gjitha = publikuara + te_reja
        ruaj_te_gjitha(te_gjitha, rregullat, sot)
        live = shkruaj_sot(pishina, te_gjitha, rregullat, konf_rubrikat, sot)
        print(f"Live sot ({sot}): {len(live)} ngjarje deri tani")
        kufiri_pishines = (sot - timedelta(days=DITE_NE_PISHINE)).isoformat()
        shkruaj_json(SKEDAR_KANDIDATET, pastro_per_ruajtje([k for k in pishina if k["publikuar"][:10] >= kufiri_pishines]))
        shkruaj_json(SKEDAR_META, meta)

    # --- HAPI 5: raporti (shfaqet në log-un e GitHub Actions) ---
    print("\n=== RAPORTI ===")
    print("Artikuj të rinj në pishinë sipas medias:", dict(raport["feed"]))
    for dita, numrat in raport["dite"].items():
        print(f"{dita}: Shqipëri {numrat.get('Shqipëri', 0)}, Kosovë {numrat.get('Kosovë', 0)}")
    if not ditet:
        print("Asnjë ditë e re për t'u mbushur (dje është publikuar tashmë).")
    for p in raport["probleme"]:
        print("PROBLEM:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
