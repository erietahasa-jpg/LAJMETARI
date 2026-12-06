/**
 * lajmet.js — Faqet "Lajmet" dhe "Rozë · VIP": lista e lajmeve me filtra.
 *
 * Eksporton edhe kartën e një lajmi, që e përdor edhe Ballina.
 */

import { elem, linkISigurt, dataNeShqip, normalizo } from "./utils.js";

/** Rubrikat me faqen e tyre, që nuk përzihen me lajmet e zakonshme (si te config/rubrikat.json). */
export const RUBRIKAT_E_VECANTA = ["Rozë", "Horoskop"];
export const eshteLajmIZakonshem = (l) => !RUBRIKAT_E_VECANTA.includes(l.rubrika);

// ---------------------------------------------------------------------------
// KARTA E NJË LAJMI
// ---------------------------------------------------------------------------

/**
 * @param {object} lajmi
 * @param {"normale"|"kryesore"|"kompakte"} [madhesia]
 *   kryesore = lajmi kryesor i Ballinës; kompakte = vetëm titulli dhe burimi
 */
export function kartaELajmit(lajmi, madhesia = "normale") {
  const url = linkISigurt(lajmi.url);
  const titulli = elem(madhesia === "kryesore" ? "h2" : "h3", { klasa: "lajm__titulli" });

  // Titulli është vetë linku drejt burimit; hapet në skedë të re
  if (url) {
    titulli.append(elem("a", {
      teksti: lajmi.titulli,
      atribute: { href: url, target: "_blank", rel: "noopener noreferrer" },
    }));
  } else {
    titulli.textContent = lajmi.titulli;
  }

  const mbulimi = lajmi.mbulimi ?? 1;
  const etiketa = elem("p", {
    klasa: "lajm__etiketa",
    femijet: [
      lajmi.live ? elem("span", { klasa: "lajm__live", teksti: "Live" }) : null,
      elem("span", { klasa: "lajm__rubrika", teksti: lajmi.rubrika }),
      elem("span", { klasa: "lajm__vendi", teksti: (lajmi.vendet ?? [lajmi.vendi]).join(" · ") }),
      mbulimi >= 3 ? elem("span", { klasa: "lajm__nxehte", teksti: `${mbulimi} media`, atribute: { title: "Ngjarje e raportuar nga shumë media" } }) : null,
    ],
  });

  const burimi = elem("p", {
    klasa: "lajm__burimi",
    femijet: [
      elem("span", { femijet: [
        mbulimi >= 2 ? elem("span", { klasa: "lajm__e-para", teksti: "E para: ", atribute: { title: "Media që e publikoi e para këtë ngjarje (sipas orës në RSS)" } }) : null,
        document.createTextNode(lajmi.burimi),
        lajmi.ora ? elem("span", { klasa: "lajm__ora", teksti: ` · ${lajmi.ora}` }) : null,
      ] }),
      url && madhesia !== "kompakte"
        ? elem("a", {
          klasa: "lajm__lexo",
          teksti: "Lexo artikullin →",
          atribute: { href: url, target: "_blank", rel: "noopener noreferrer", "aria-label": `Lexo artikullin te ${lajmi.burimi}` },
        })
        : null,
    ],
  });

  return elem("article", {
    klasa: `lajm lajm--${madhesia}`,
    atribute: { "data-vendi": lajmi.vendi, "data-rubrika": lajmi.rubrika },
    femijet: [
      etiketa,
      titulli,
      madhesia !== "kompakte" && lajmi.permbledhja
        ? elem("p", { klasa: "lajm__permbledhja", teksti: lajmi.permbledhja })
        : null,
      burimi,
      madhesia !== "kompakte" ? burimetETjera(lajmi) : null,
    ],
  });
}

/** "Edhe te 3 media": lista e mediave të tjera, me orën dhe sa minuta pas së parës. */
function burimetETjera(lajmi) {
  const te_tjeret = lajmi.burimet_e_tjera ?? [];
  if (!te_tjeret.length) return null;
  const emrat = [...new Set(te_tjeret.map((b) => b.burimi))];
  return elem("details", {
    klasa: "lajm__te-tjeret",
    femijet: [
      elem("summary", { teksti: `Edhe te ${emrat.length} ${emrat.length === 1 ? "media" : "media të tjera"}` }),
      elem("ul", { femijet: te_tjeret.map((b) => {
        const url = linkISigurt(b.url);
        return elem("li", { femijet: [
          url ? elem("a", { teksti: b.burimi, atribute: { href: url, target: "_blank", rel: "noopener noreferrer" } })
              : elem("span", { teksti: b.burimi }),
          b.ora ? elem("span", { klasa: "lajm__vonesa", teksti: ` ${b.ora}${b.vonesa_min != null ? ` (+${kohezgjatja(b.vonesa_min)})` : ""}` }) : null,
        ] });
      }) }),
    ],
  });
}

/** 95 → "1 orë 35 min" */
export function kohezgjatja(minuta) {
  if (minuta < 60) return `${minuta} min`;
  const o = Math.floor(minuta / 60), m = minuta % 60;
  return m ? `${o} orë ${m} min` : `${o} orë`;
}

// ---------------------------------------------------------------------------
// FAQJA E LISTËS
// ---------------------------------------------------------------------------

/**
 * @param {HTMLElement} pamja
 * @param {{ lajmet: object[], seksioni: ""|"Rozë", parametrat: URLSearchParams }} opsione
 */
export function vizatoLajmet(pamja, { lajmet, seksioni, parametrat, arkiva }) {
  // Të gjitha lajmet e ngarkuara deri tani (ditët e fundit + muajt e arkivës që hapen)
  let teGjitha = lajmet;
  const iSeksionit = (l) => (seksioni ? l.rubrika === seksioni : eshteLajmIZakonshem(l));

  // Filtrat; rubrika mund të vijë nga linku (p.sh. #lajmet?rubrika=Sport nga Ballina)
  const filtrat = { vendi: "", rubrika: parametrat.get("rubrika") ?? "", data: "", burimi: "", kerko: "", teMedha: false };
  const DITE_NE_FAQE = 4;
  let diteTeShfaqura = DITE_NE_FAQE;

  // --- Koka e faqes ---
  pamja.append(elem("header", {
    klasa: `seksion-koka${seksioni ? " seksion-koka--roze" : ""}`,
    femijet: [
      elem("p", { klasa: "seksion-koka__mbititull", teksti: seksioni ? "Showbiz dhe jeta e VIP-ave" : "Arkivi i lajmeve" }),
      elem("h1", { klasa: "seksion-koka__titulli", teksti: seksioni ? "Rozë · VIP" : "Lajmet" }),
      elem("p", {
        klasa: "seksion-koka__pershkrimi",
        teksti: "Të gjitha lajmet e mediave, pa dublikata: kur disa media japin të njëjtën ngjarje, e shfaqim një herë, me median që e dha të parën.",
      }),
    ],
  }));

  // --- Shiriti i filtrave ---
  const butonatVendi = ["", "Shqipëri", "Kosovë"].map((v) =>
    elem("button", { teksti: v || "Të gjitha", atribute: { type: "button", "data-vendi": v } }));
  const zgjedhesiRubrikes = perzgjedhes("Rubrika", [], filtrat.rubrika);
  const zgjedhesiDates = perzgjedhes("Data", [], "");
  const zgjedhesiBurimit = perzgjedhes("Media", [], "");
  const kerkimi = elem("input", { atribute: { type: "search", placeholder: "Kërko në tituj dhe përmbledhje…" } });
  const teMedha = elem("input", { atribute: { type: "checkbox" } });

  pamja.append(elem("div", {
    klasa: "filtrat",
    atribute: { role: "search" },
    femijet: [
      elem("div", { klasa: "segmente", atribute: { role: "group", "aria-label": "Vendi" }, femijet: butonatVendi }),
      seksioni ? null : zgjedhesiRubrikes.etiketa,
      zgjedhesiDates.etiketa,
      zgjedhesiBurimit.etiketa,
      elem("label", { klasa: "filtrat__fusha filtrat__kerko", femijet: [elem("span", { teksti: "Kërko" }), kerkimi] }),
      elem("label", { klasa: "filtrat__cek", femijet: [teMedha, elem("span", { teksti: "Vetëm ngjarjet e mëdha (3+ media)" })] }),
    ],
  }));

  const gjendjaArkives = elem("p", { klasa: "arkiva-gjendja" });
  const lista = elem("div", { klasa: "lajmet-lista", atribute: { "aria-live": "polite" } });
  const meShume = elem("button", { klasa: "buton-me-shume", teksti: "Shfaq më shumë ditë", atribute: { type: "button" } });
  pamja.append(gjendjaArkives, lista, meShume);

  /** Përditëson opsionet e filtrave sipas lajmeve që janë ngarkuar. */
  function rifreskoOpsionet() {
    const teSeksionit = teGjitha.filter(iSeksionit);
    const vendos = (zgjedhesi, opsionet) => {
      const vlera = zgjedhesi.select.value;
      zgjedhesi.select.replaceChildren(new Option("Të gjitha", ""));
      for (const [v, t] of opsionet) zgjedhesi.select.add(new Option(t, v));
      zgjedhesi.select.value = vlera;
    };
    vendos(zgjedhesiRubrikes, [...new Set(teSeksionit.map((l) => l.rubrika))].sort((a, b) => a.localeCompare(b, "sq")).map((r) => [r, r]));
    if (filtrat.rubrika) zgjedhesiRubrikes.select.value = filtrat.rubrika;
    vendos(zgjedhesiDates, [...new Set(teSeksionit.map((l) => l.data))].sort().reverse().map((d) => [d, dataNeShqip(d)]));
    const mediat = new Set();
    teSeksionit.forEach((l) => { mediat.add(l.burimi); (l.burimet_e_tjera ?? []).forEach((b) => mediat.add(b.burimi)); });
    vendos(zgjedhesiBurimit, [...mediat].sort((a, b) => a.localeCompare(b, "sq")).map((m) => [m, m]));
  }

  // --- Arkiva: muajt e vjetër ngarkohen vetëm kur duhen ---
  let arkivaENgarkuar = !arkiva;
  async function ngarkoArkiven() {
    if (arkivaENgarkuar) return;
    arkivaENgarkuar = true;
    gjendjaArkives.textContent = "Po ngarkohet arkiva e plotë…";
    const muajt = await arkiva();
    const ids = new Set(teGjitha.map((l) => l.id));
    teGjitha = [...teGjitha, ...muajt.filter((l) => !ids.has(l.id))]
      .sort((a, b) => b.data.localeCompare(a.data) || (b.mbulimi ?? 1) - (a.mbulimi ?? 1) || (b.ora ?? "").localeCompare(a.ora ?? ""));
    const ditet = new Set(teGjitha.map((l) => l.data));
    gjendjaArkives.textContent = `Arkiva: ${teGjitha.length} lajme në ${ditet.size} ditë.`;
    rifreskoOpsionet();
    vizatoListen();
  }

  // --- Ngjarjet: çdo ndryshim përditëson filtrat dhe rivizaton listën ---
  const ndrysho = () => { diteTeShfaqura = DITE_NE_FAQE; vizatoListen(); };
  butonatVendi.forEach((b) => b.addEventListener("click", () => { filtrat.vendi = b.dataset.vendi; ndrysho(); }));
  zgjedhesiRubrikes.select.addEventListener("change", (e) => { filtrat.rubrika = e.target.value; ndrysho(); });
  zgjedhesiDates.select.addEventListener("change", (e) => { filtrat.data = e.target.value; ndrysho(); });
  zgjedhesiBurimit.select.addEventListener("change", (e) => { filtrat.burimi = e.target.value; ndrysho(); });
  teMedha.addEventListener("change", () => { filtrat.teMedha = teMedha.checked; ndrysho(); });
  kerkimi.addEventListener("input", () => {
    filtrat.kerko = normalizo(kerkimi.value);
    if (filtrat.kerko.length >= 3) ngarkoArkiven();     // kërkimi shkon në gjithë arkivin
    ndrysho();
  });
  meShume.addEventListener("click", () => {
    diteTeShfaqura += DITE_NE_FAQE;
    vizatoListen();
    if (!arkivaENgarkuar) ngarkoArkiven();
  });

  function vizatoListen() {
    butonatVendi.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.vendi === filtrat.vendi)));

    const teFiltruara = teGjitha.filter((l) => iSeksionit(l) &&
      (!filtrat.vendi || (l.vendet ?? [l.vendi]).includes(filtrat.vendi)) &&
      (!filtrat.rubrika || l.rubrika === filtrat.rubrika) &&
      (!filtrat.data || l.data === filtrat.data) &&
      (!filtrat.burimi || l.burimi === filtrat.burimi || (l.burimet_e_tjera ?? []).some((b) => b.burimi === filtrat.burimi)) &&
      (!filtrat.teMedha || (l.mbulimi ?? 1) >= 3) &&
      (!filtrat.kerko || normalizo(`${l.titulli} ${l.permbledhja} ${l.burimi}`).includes(filtrat.kerko)));

    lista.replaceChildren();
    if (teFiltruara.length === 0) {
      lista.append(elem("p", {
        klasa: "bosh",
        teksti: arkivaENgarkuar ? "Asnjë lajm nuk përputhet me filtrat e zgjedhur." : "Asnjë lajm në ditët e fundit. Po kërkoj edhe në arkivë…",
      }));
      meShume.hidden = true;
      if (!arkivaENgarkuar) ngarkoArkiven();
      return;
    }

    // Grupim sipas datës, më të rejat sipër; shfaqen vetëm disa ditë njëherësh (faqja mbetet e shpejtë)
    const sipasDates = teFiltruara.reduce((m, l) => m.set(l.data, [...(m.get(l.data) ?? []), l]), new Map());
    const ditet = [...sipasDates].slice(0, diteTeShfaqura);
    for (const [data, grupi] of ditet) {
      const artikuj = grupi.reduce((s, l) => s + (l.mbulimi ?? 1), 0);
      lista.append(elem("section", {
        klasa: "dita",
        femijet: [
          elem("h2", { klasa: "dita__titulli", femijet: [
            elem("span", { teksti: dataNeShqip(data) }),
            elem("span", { klasa: "dita__numri", teksti: `${grupi.length} ngjarje · ${artikuj} artikuj` }),
          ] }),
          elem("div", { klasa: "dita__rrjeta", femijet: grupi.map((l) => kartaELajmit(l)) }),
        ],
      }));
    }
    meShume.hidden = sipasDates.size <= diteTeShfaqura && arkivaENgarkuar;
  }

  rifreskoOpsionet();
  vizatoListen();
  return () => {};
}

/** Krijon një <label> me <select> dhe opsionin "Të gjitha". */
function perzgjedhes(titulli, opsionet, vleraFillestare) {
  const select = elem("select");
  select.add(new Option("Të gjitha", ""));
  for (const [vlera, teksti] of opsionet) select.add(new Option(teksti, vlera));
  select.value = vleraFillestare;
  const etiketa = elem("label", { klasa: "filtrat__fusha", femijet: [elem("span", { teksti: titulli }), select] });
  return { etiketa, select };
}
