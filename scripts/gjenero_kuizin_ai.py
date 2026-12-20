"""
gjenero_kuizin_ai.py — "KUIZI I LAJMEVE" ME GENERATIVE AI (GitHub Models)

Çdo ditë, nga lajmet e ditës së fundit të publikuar (data/lajme.json), një model gjuhësor
krijon 5 pyetje me 4 opsione. Pyetjet ruhen te data/kuizi_ai.json dhe faqja i shfaq
te Lojëra → "Kuizi i lajmeve", me etiketën ✦ AI.

Si mbrohemi nga gabimet e AI-së:
  1. Modeli merr VETËM titujt dhe përmbledhjet e lajmeve (asgjë tjetër) dhe udhëzohet
     të pyesë vetëm për fakte që shkruhen aty.
  2. Çdo pyetje duhet të tregojë numrin e lajmit nga e ka marrë. Linku te burimi merret
     nga të dhënat tona, jo nga AI, ndaj nuk mund të jetë i shpikur.
  3. Kontroll automatik: 4 opsione të ndryshme, një përgjigje e saktë, dhe përgjigja e
     saktë duhet të gjendet (si fjalë) në titullin ose përmbledhjen e lajmit. Pyetjet
     që nuk e kalojnë hidhen poshtë.
  4. Nëse AI nuk punon (pa token, kuota e mbaruar, gabim), skripti del pa prishur asgjë:
     faqja thjesht nuk e shfaq kuizin e lajmeve atë ditë.

Ekzekutimi:
  GITHUB_TOKEN=... python scripts/gjenero_kuizin_ai.py      # në GitHub Actions token-i jepet vetë
  python scripts/gjenero_kuizin_ai.py --prove               # tregon prompt-in, pa thirrur AI-në
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# ---------------------------------------------------------------------------
# KONFIGURIMI
# ---------------------------------------------------------------------------
RRENJA = Path(__file__).resolve().parent.parent
SKEDAR_LAJMET = RRENJA / "data" / "lajme.json"
SKEDAR_META = RRENJA / "data" / "meta.json"
SKEDAR_DALJE = RRENJA / "data" / "kuizi_ai.json"
ZONA = ZoneInfo("Europe/Tirane")

API_URL = "https://models.github.ai/inference/chat/completions"
# Modeli kryesor dhe rezerva (nëse kuota e të parit mbaron). Mund të ndryshohen me MODELI=...
MODELET = [m for m in [os.environ.get("MODELI"), "openai/gpt-4.1", "openai/gpt-4.1-mini"] if m]

PYETJE_NE_DITE = 5        # sa pyetje shfaq faqja
PYETJE_KERKUAR = 8        # sa i kërkojmë AI-së (disa mund të hidhen poshtë nga kontrolli)
LAJME_PER_AI = 18         # sa ngjarje i dërgojmë modelit (më të mbuluarat e ditës)
DITE_QE_RUHEN = 14
RUBRIKA_JASHTE = {"Rozë", "Horoskop"}   # nuk bëjmë pyetje për VIP ose horoskop
KUFIRI_RUBRIKES = {"Kronikë": 2}         # pak kronikë: kuizi nuk duhet të jetë për krime; të tjerat max 5


# ---------------------------------------------------------------------------
# NDIHMËSE
# ---------------------------------------------------------------------------
def lexo_json(shtegu: Path, parazgjedhur):
    try:
        return json.loads(shtegu.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return parazgjedhur


def normalizo(teksti: str) -> str:
    """Shkronja të vogla, pa ë/ç dhe pa shenja pikësimi — për krahasime të thjeshta."""
    t = unicodedata.normalize("NFKD", teksti.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", t)


FJALE_BOSHE = {"dhe", "per", "nga", "nje", "nje", "eshte", "jane", "qe", "te", "ne", "me", "se",
               "por", "nuk", "kane", "ka", "ishte", "edhe", "mbi", "pas", "para", "si", "i", "e"}


def fjalet_kyce(teksti: str) -> set[str]:
    return {f for f in normalizo(teksti).split() if (len(f) >= 3 or f.isdigit()) and f not in FJALE_BOSHE}


def zgjidh_lajmet(lajmet: list[dict], dita: str) -> list[dict]:
    """Ngjarjet e ditës, renditur sipas sa media i raportuan (më të rëndësishmet sipër)."""
    te_dites = [l for l in lajmet if l.get("data") == dita and l.get("rubrika") not in RUBRIKA_JASHTE]
    te_dites.sort(key=lambda l: (-(l.get("mbulimi") or 1), l.get("id", "")))
    # Larmi: jo më shumë se 5 ngjarje nga e njëjta rubrikë (2 për Kronikë)
    zgjedhur, sipas_rubrikes = [], {}
    for l in te_dites:
        r = l.get("rubrika", "")
        if sipas_rubrikes.get(r, 0) >= KUFIRI_RUBRIKES.get(r, 5):
            continue
        sipas_rubrikes[r] = sipas_rubrikes.get(r, 0) + 1
        zgjedhur.append(l)
        if len(zgjedhur) >= LAJME_PER_AI:
            break
    return zgjedhur


# ---------------------------------------------------------------------------
# PROMPT-I
# ---------------------------------------------------------------------------
UDHEZIMI = f"""Je redaktor i një gazete shqiptare dhe përgatit "Kuizin e lajmeve" për lexuesit.
Të jepen lajmet e djeshme nga Shqipëria, Kosova dhe bota, secili me numër [n].

Krijo {PYETJE_KERKUAR} pyetje me zgjedhje të shumëfishtë, në shqipe standarde, të qartë dhe pa gabime drejtshkrimore.

Rregulla të detyrueshme:
- Çdo pyetje bazohet në NJË lajm dhe përgjigja e saktë shkruhet qartë në titullin ose përmbledhjen e atij lajmi. Mos përdor njohuri të jashtme dhe mos shpik fakte.
- Përgjigja e saktë përdor të njëjtat fjalë/emra/numra si teksti i lajmit.
- 4 opsione të shkurtra (deri në 8 fjalë), të gjitha të besueshme, vetëm njëra e saktë. Mos përdor "Të gjitha më sipër" ose "Asnjëra".
- Pyetjet të jenë për lajme të ndryshme dhe rubrika të ndryshme (politikë, ekonomi, sport, botë, kulturë, teknologji…).
- Shmang pyetjet për viktima, vdekje, krime ose tragjedi personale; shmang emrat e personave privatë.
- Pyetja duhet të kuptohet pa e lexuar lajmin (përmend kontekstin: vendin, institucionin, ngjarjen).
- "shpjegim": një fjali e shkurtër që tregon faktin nga lajmi.

Kthe VETËM JSON në këtë formë:
{{"pyetjet": [{{"lajmi": 3, "pyetja": "...", "opsionet": ["...", "...", "...", "..."], "sakte": 0, "shpjegim": "..."}}]}}
ku "lajmi" është numri [n] i lajmit dhe "sakte" është indeksi (0–3) i opsionit të saktë."""


def nderto_mesazhin(lajmet: list[dict]) -> str:
    rreshtat = []
    for i, l in enumerate(lajmet, start=1):
        rreshtat.append(
            f"[{i}] ({l.get('vendi', '')} · {l.get('rubrika', '')})\n"
            f"Titulli: {l.get('titulli', '').strip()}\n"
            f"Përmbledhja: {l.get('permbledhja', '').strip()}"
        )
    return "\n\n".join(rreshtat)


# ---------------------------------------------------------------------------
# THIRRJA E MODELIT
# ---------------------------------------------------------------------------
def thirr_modelin(modeli: str, mesazhi: str, token: str) -> dict:
    pergjigja = requests.post(
        API_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json={
            "model": modeli,
            "messages": [
                {"role": "system", "content": UDHEZIMI},
                {"role": "user", "content": mesazhi},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        },
        timeout=120,
    )
    if pergjigja.status_code != 200:
        raise RuntimeError(f"{modeli}: HTTP {pergjigja.status_code} — {pergjigja.text[:300]}")
    teksti = pergjigja.json()["choices"][0]["message"]["content"]
    # Disa modele e mbështjellin JSON-in me ```json … ```
    teksti = re.sub(r"^```(?:json)?\s*|\s*```$", "", teksti.strip())
    return json.loads(teksti)


# ---------------------------------------------------------------------------
# KONTROLLI I PYETJEVE
# ---------------------------------------------------------------------------
def kontrollo_pyetjet(te_dhenat: dict, lajmet: list[dict]) -> tuple[list[dict], list[str]]:
    """Mban vetëm pyetjet e rregullta dhe të mbështetura te lajmi. Kthen (pyetjet, arsyet e refuzimit)."""
    pranuar, refuzuar, lajme_te_perdorura = [], [], set()

    for p in te_dhenat.get("pyetjet", []) if isinstance(te_dhenat, dict) else []:
        try:
            n = int(p["lajmi"])
            pyetja = str(p["pyetja"]).strip()
            opsionet = [str(o).strip() for o in p["opsionet"]]
            sakte = int(p["sakte"])
            shpjegim = str(p.get("shpjegim", "")).strip()
        except (KeyError, TypeError, ValueError):
            refuzuar.append("formë e gabuar")
            continue

        if not 1 <= n <= len(lajmet):
            refuzuar.append(f"lajmi [{n}] nuk ekziston")
            continue
        if n in lajme_te_perdorura:
            refuzuar.append(f"lajmi [{n}] u përdor dy herë")
            continue
        if len(opsionet) != 4 or not 0 <= sakte <= 3:
            refuzuar.append(f"[{n}] nuk ka 4 opsione / indeks i gabuar")
            continue
        if any(not o or len(o) > 90 for o in opsionet) or len({normalizo(o).strip() for o in opsionet}) != 4:
            refuzuar.append(f"[{n}] opsione bosh, shumë të gjata ose të përsëritura")
            continue
        if not 10 <= len(pyetja) <= 220:
            refuzuar.append(f"[{n}] pyetja ka gjatësi të çuditshme")
            continue

        # Përgjigja e saktë duhet të ketë të paktën një fjalë kyçe që gjendet në tekstin e lajmit
        lajmi = lajmet[n - 1]
        burimi = fjalet_kyce(f"{lajmi.get('titulli', '')} {lajmi.get('permbledhja', '')}")
        fjalet_e_sakte = fjalet_kyce(opsionet[sakte])
        if not fjalet_e_sakte or not (fjalet_e_sakte & burimi):
            refuzuar.append(f"[{n}] përgjigja '{opsionet[sakte]}' nuk gjendet te lajmi")
            continue

        lajme_te_perdorura.add(n)
        pranuar.append({
            "pyetja": pyetja,
            "opsionet": opsionet,
            "sakte": sakte,
            "shpjegim": shpjegim[:300],
            # Linku dhe titulli merren nga të dhënat tona, jo nga AI
            "lajmi": {
                "titulli": lajmi.get("titulli", ""),
                "burimi": lajmi.get("burimi", ""),
                "url": lajmi.get("url", ""),
            },
        })
    return pranuar, refuzuar


# ---------------------------------------------------------------------------
# PROGRAMI KRYESOR
# ---------------------------------------------------------------------------
def main() -> int:
    prove = "--prove" in sys.argv
    sot = datetime.now(ZONA).date().isoformat()

    dalja = lexo_json(SKEDAR_DALJE, {})
    ditet = dalja.get("ditet", {})
    if sot in ditet and not prove:
        print(f"Kuizi i lajmeve për {sot} ekziston. Asgjë për të bërë.")
        return 0

    meta = lexo_json(SKEDAR_META, {})
    lajmet_te_gjitha = lexo_json(SKEDAR_LAJMET, [])
    dita_lajmeve = meta.get("fundit") or max((l.get("data", "") for l in lajmet_te_gjitha), default="")
    lajmet = zgjidh_lajmet(lajmet_te_gjitha, dita_lajmeve)
    if len(lajmet) < PYETJE_NE_DITE:
        print(f"Vetëm {len(lajmet)} lajme për {dita_lajmeve or '?'}; kuizi nuk krijohet.")
        return 0

    mesazhi = nderto_mesazhin(lajmet)
    if prove:
        print(UDHEZIMI, "\n\n", mesazhi)
        return 0

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Mungon GITHUB_TOKEN; kuizi i lajmeve nuk krijohet sot.")
        return 0

    pyetjet, modeli_i_perdorur = [], None
    for modeli in MODELET:
        try:
            te_dhenat = thirr_modelin(modeli, mesazhi, token)
        except Exception as gabim:  # rrjeti, kuota, JSON i prishur…
            print(f"Gabim: {gabim}")
            continue
        pyetjet, refuzuar = kontrollo_pyetjet(te_dhenat, lajmet)
        for arsye in refuzuar:
            print(f"  · hedhur poshtë: {arsye}")
        if len(pyetjet) >= PYETJE_NE_DITE:
            modeli_i_perdorur = modeli
            break
        print(f"{modeli}: vetëm {len(pyetjet)} pyetje kaluan kontrollin; provoj modelin tjetër.")

    if not modeli_i_perdorur:
        print("Asnjë model nuk dha mjaft pyetje të vlefshme; kuizi i lajmeve nuk krijohet sot.")
        return 0

    ditet[sot] = {
        "data_e_lajmeve": dita_lajmeve,
        "modeli": modeli_i_perdorur,
        "krijuar": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pyetjet": pyetjet[:PYETJE_NE_DITE],
    }
    # Ruajmë vetëm ditët e fundit
    ditet = dict(sorted(ditet.items())[-DITE_QE_RUHEN:])
    SKEDAR_DALJE.write_text(json.dumps({
        "_shpjegim": "Kuizi i lajmeve, krijuar çdo ditë nga AI (GitHub Models) nga lajmet e ditës "
                     "së kaluar. Gjeneruar nga scripts/gjenero_kuizin_ai.py.",
        "ditet": ditet,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"U krijua kuizi i lajmeve për {sot} ({len(ditet[sot]['pyetjet'])} pyetje, {modeli_i_perdorur}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
