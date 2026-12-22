/**
 * Compatibilité anciens moteurs WebKit (app Mac sur macOS 10.15 / 11.0–11.2, Safari < 14.1).
 *
 * Ces moteurs ne gèrent pas `gap` dans les mises en page flex (seulement en grid) : tous les éléments se
 * collent. Ici, chaque règle CSS « display: flex + gap » est convertie en marges équivalentes entre enfants,
 * dans une feuille de style ajoutée à la fin. Rien n'est fait sur un moteur récent.
 *
 * Convention dans styles.css : une règle qui définit `gap` sur un flex déclare aussi son `display`
 * (et son `flex-direction` si colonne), pour que la conversion sache dans quel sens espacer.
 *
 * Test sur un navigateur récent : ajouter `?compat=flexgap` à l'adresse (désactive le vrai `gap` et
 * applique l'émulation).
 */

const FORCE = typeof location !== "undefined" && /[?&]compat=flexgap\b/.test(location.search + location.hash);

export function supportsFlexGap(): boolean {
  const d = document.createElement("div");
  d.style.cssText = "display:flex;flex-direction:column;row-gap:1px;position:absolute;visibility:hidden";
  d.appendChild(document.createElement("div"));
  d.appendChild(document.createElement("div"));
  document.body.appendChild(d);
  const ok = d.scrollHeight === 1;
  d.remove();
  return ok;
}

const isZero = (v: string) => !v || v === "normal" || /^0(px|rem|em|%)?$/.test(v.trim());

function rulesFor(rule: CSSStyleRule): string[] {
  const s = rule.style;
  if (s.display !== "flex" && s.display !== "inline-flex") return [];
  const rowGap = s.getPropertyValue("row-gap");
  const colGap = s.getPropertyValue("column-gap");
  if (!rowGap && !colGap) return [];
  const column = s.flexDirection === "column";
  const wrap = s.flexWrap === "wrap";
  const sels = rule.selectorText.split(",").map((x) => x.trim()).filter(Boolean);
  const each = (suffix: string, body: string) => `${sels.map((x) => `${x}${suffix}`).join(", ")} { ${body} }`;
  const out: string[] = [];
  if (FORCE) out.push(each("", "gap: 0 !important;"));
  if (!column) {
    // Texte brut à côté d'une icône (« [icône] Recherche ») : invisible pour les sélecteurs CSS,
    // les éléments voisins d'un texte sont marqués par markTextNeighbours()
    rowSelectors.push(...sels);
    const cg = isZero(colGap) ? "0" : colGap;
    out.push(each(' > [data-cg~="r"]', `margin-right: ${cg};`));
    out.push(each(' > [data-cg~="l"]', `margin-left: ${cg};`));
  }
  if (column) {
    // Les gaps à 0 sont émis aussi : une règle plus spécifique (ex. .export-dialog) annule ainsi l'espacement
    out.push(each(" > * + *", `margin-top: ${isZero(rowGap) ? "0" : rowGap};`));
  } else if (wrap) {
    const cg = isZero(colGap) ? "0" : colGap;
    const rg = isZero(rowGap) ? "0" : rowGap;
    out.push(each(" > *", `margin-right: ${cg}; margin-bottom: ${rg};`));
    out.push(each(" > :last-child", "margin-right: 0;"));
    out.push(each("", `margin-bottom: calc(-1 * ${rg});`));
  } else {
    out.push(each(" > * + *", `margin-left: ${isZero(colGap) ? "0" : colGap};`));
  }
  return out;
}

function collect(rules: CSSRuleList, out: string[]): void {
  for (const r of Array.from(rules)) {
    if (r.type === CSSRule.STYLE_RULE) {
      out.push(...rulesFor(r as CSSStyleRule));
    } else if (r.type === CSSRule.MEDIA_RULE) {
      const m = r as CSSMediaRule;
      const inner: string[] = [];
      collect(m.cssRules, inner);
      if (inner.length) out.push(`@media ${m.media.mediaText} { ${inner.join("\n")} }`);
    }
  }
}

function build(): boolean {
  const out: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    let rules: CSSRuleList;
    try {
      rules = sheet.cssRules;
    } catch {
      continue; // feuille d'un autre domaine
    }
    collect(rules, out);
  }
  if (!out.length) return false;
  const style = document.createElement("style");
  style.id = "compat-flex-gap";
  style.textContent = out.join("\n");
  // Placée AVANT les styles de l'app : à spécificité égale, leurs marges explicites (margin-top: auto qui
  // pousse un bloc en bas, margin-left: auto…) restent prioritaires sur l'espacement émulé
  document.head.insertBefore(style, document.head.firstChild);
  return true;
}

const rowSelectors: string[] = [];

const hasText = (n: Node | null) => !!n && n.nodeType === Node.TEXT_NODE && !!n.textContent?.trim();

/** Marque les éléments collés à un texte brut dans un flex horizontal (data-cg="l" / "r"). Ne touche qu'à cet attribut. */
function markTextNeighbours(): void {
  if (!rowSelectors.length) return;
  const containers = new Set<Element>();
  for (const sel of rowSelectors) {
    if (sel.includes("::")) continue; // pseudo-élément : pas d'enfants réels
    try {
      document.querySelectorAll(sel).forEach((c) => containers.add(c));
    } catch {
      // sélecteur inconnu de ce moteur
    }
  }
  containers.forEach((c) => {
    for (const el of Array.from(c.children)) {
      let prev = el.previousSibling;
      while (prev && prev.nodeType === Node.TEXT_NODE && !prev.textContent?.trim()) prev = prev.previousSibling;
      let next = el.nextSibling;
      while (next && next.nodeType === Node.TEXT_NODE && !next.textContent?.trim()) next = next.nextSibling;
      const v = [hasText(prev) ? "l" : "", hasText(next) ? "r" : ""].filter(Boolean).join(" ");
      if (v) {
        if (el.getAttribute("data-cg") !== v) el.setAttribute("data-cg", v);
      } else if (el.hasAttribute("data-cg")) {
        el.removeAttribute("data-cg");
      }
    }
  });
}

function watchTextNeighbours(): void {
  let queued = false;
  const run = () => {
    queued = false;
    markTextNeighbours();
  };
  // Le contenu change avec React : on re-marque au plus une fois par image
  new MutationObserver(() => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(run);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  run();
}

export function installCompat(): void {
  if (!FORCE && supportsFlexGap()) return;
  const start = () => {
    if (build()) watchTextNeighbours();
  };
  // Les styles peuvent ne pas être encore chargés : on réessaie au chargement complet de la page
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, { once: true });
}
