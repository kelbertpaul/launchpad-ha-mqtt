// Le visuel « Météo » avec les vraies données. Il reprend les dessins de la démonstration
// de visuels.mjs (soleil, pluie, neige) et ajoute les autres temps connus de Home Assistant.
const { sin, floor, max, min, round } = Math;

const NOIR = [0, 0, 0];
const mul = (c, k) => c.map((v) => v * k);
const hash = (x, y) => {
  const s = sin(x * 127.1 + y * 311.7) * 43758.5453;
  return s - floor(s);
};
const modulo = (a, b) => ((a % b) + b) % b;

const SOLEIL = ['X..XX..X', '.X....X.', '...XX...', 'X.XXXX.X', 'X.XXXX.X', '...XX...', '.X....X.', 'X..XX..X'];
const LUNE = ['...XXX..', '..XX....', '.XXX....', '.XXX....', '.XXXX...', '..XXXXX.', '...XXX..', '........'];
const NUAGE = ['..CCC...', '.CCCCCC.', 'CCCCCCCC', 'CCCCCCCC'];
const ECLAIRCIE = ['.....SS.', '....SSSS', '..CCSSSS', '.CCCCSS.', 'CCCCCCC.', 'CCCCCCCC', '........', '........'];
const ECLAIR = ['....XX..', '...XX...', '..XXXX..', '....X...'];
const INCONNU = ['..XXXX..', '.XX..XX.', '.....XX.', '....XX..', '...XX...', '...XX...', '........', '...XX...'];

const FOND_JOUR = [0, 0.05, 0.16];
const FOND_NUIT = [0.004, 0.01, 0.055];
const JAUNE = [1, 0.68, 0.05];
const PALE = [0.9, 0.85, 0.65];
const GRIS = [0.45, 0.5, 0.6];
const GRIS_SOMBRE = [0.3, 0.38, 0.5];
const GRIS_CLAIR = [0.65, 0.72, 0.85];
const PLUIE = [0.05, 0.35, 1];
const NEIGE = [0.9, 0.95, 1];

const etoile = (x, g, t) => {
  const h = hash(x + 3, g + 7);
  return h > 0.8 ? mul([0.8, 0.85, 1], 0.15 + 0.6 * (0.5 + 0.5 * sin(t * (0.6 + h) + h * 90)) ** 3) : FOND_NUIT;
};
/** Ce qui tombe sous le nuage : vitesse en rangées par seconde. */
const goutte = (x, g, t, vitesse) => modulo(g - t * vitesse + hash(x, 3) * 5, 5) < 1;
const flash = (t) => t % 2.8 < 0.12 || (t % 2.8 > 0.25 && t % 2.8 < 0.45);

/** Un nuage en haut, et `dessous(x, g)` sur les quatre rangées du bas. */
const sousNuage = (couleur, dessous) => (x, g) =>
  g < 4 ? (NUAGE[g][x] === 'C' ? couleur : NOIR) : dessous(x, g);
const pluie = (t, vitesse, colonne) => (x, g) =>
  colonne(x) && goutte(x, g, t, vitesse) ? PLUIE : NOIR;
const orage = (t, autour) => (x, g) =>
  ECLAIR[g - 4][x] === 'X' ? mul([1, 0.85, 0.2], flash(t) ? 1 : 0.3) : autour(x, g);
const impaire = (x) => x % 2 === 1;

// Un dessin par état de Home Assistant : (x, g) => couleur, g de 0 à 7 depuis le haut.
const DESSINS = {
  sunny: (t) => (x, g) =>
    SOLEIL[g][x] === 'X'
      ? mul(JAUNE, g > 1 && g < 6 && x > 1 && x < 6 ? 1 : 0.55 + 0.45 * sin(t * 2.2))
      : FOND_JOUR,
  'clear-night': (t) => (x, g) => (LUNE[g][x] === 'X' ? PALE : etoile(x, g, t)),
  partlycloudy: (t, nuit) => (x, g) =>
    ({ S: nuit ? PALE : JAUNE, C: GRIS_CLAIR })[ECLAIRCIE[g][x]] ?? (nuit ? etoile(x, g, t) : FOND_JOUR),
  cloudy: (t) => (x, g) =>
    g > 1 && g < 6 && NUAGE[g - 2][x] === 'C' ? mul(GRIS, 0.8 + 0.2 * sin(x * 0.8 + t)) : [0.01, 0.015, 0.03],
  fog: (t) => (x, g) =>
    g % 2 ? NOIR : mul(GRIS, 0.35 + 0.45 * (0.5 + 0.5 * sin(x * 0.8 + g * 2 + (g % 4 ? t : -t) * 0.7))),
  windy: (t) => (x, g) => {
    const f = modulo(x - t * 6 - g * 3.7, 12);
    return g % 2 && f < 5 ? mul([0.5, 0.85, 0.9], 0.2 + 0.16 * f) : NOIR;
  },
  rainy: (t) => sousNuage(GRIS_SOMBRE, pluie(t, 7, impaire)),
  pouring: (t) => sousNuage(mul(GRIS_SOMBRE, 0.7), pluie(t, 11, (x) => x % 3 !== 2)),
  snowy: (t) => sousNuage(GRIS_CLAIR, (x, g) => (x % 2 === floor(g / 2) % 2 && goutte(x, g, t, 2) ? NEIGE : NOIR)),
  'snowy-rainy': (t) =>
    sousNuage(GRIS, (x, g) => (impaire(x) ? pluie(t, 7, impaire)(x, g) : goutte(x, g, t, 2) ? NEIGE : NOIR)),
  hail: (t) => sousNuage(GRIS_SOMBRE, (x, g) => (impaire(x) && goutte(x, g, t, 9) ? NEIGE : NOIR)),
  lightning: (t) => sousNuage(mul(GRIS_SOMBRE, flash(t) ? 1.6 : 0.8), orage(t, () => NOIR)),
  'lightning-rainy': (t) =>
    sousNuage(mul(GRIS_SOMBRE, flash(t) ? 1.6 : 0.8), orage(t, pluie(t, 7, (x) => x % 7 === 0 || x === 6))),
};
DESSINS['windy-variant'] = DESSINS.windy;
export const TEMPS = Object.keys(DESSINS);

/** Rangées allumées du thermomètre : une par tranche de 5 °C, de moins de 0 à 30 et plus. */
export const niveau = (degres) => max(1, min(8, floor(round(degres * 10) / 50) + 2));
const COULEURS = [[0.1, 0.35, 1], [0.1, 0.35, 1], [0.1, 0.7, 0.6], [0.1, 0.7, 0.6], [1, 0.45, 0], [1, 0.3, 0], [1, 0.12, 0], [1, 0, 0]];

/** `donnees` : { etat, degres, nuit }, null si la météo est inconnue, ou undefined tant que
 * Home Assistant n'a pas répondu. */
export default function meteo(x, y, t, donnees) {
  if (y === 0 || donnees === undefined) return NOIR;
  if (x === 8) {
    if (!Number.isFinite(donnees?.degres)) return NOIR;
    const n = niveau(donnees.degres);
    return 9 - y <= n ? COULEURS[n - 1] : NOIR;
  }
  const dessin = Object.hasOwn(DESSINS, donnees?.etat ?? '') ? DESSINS[donnees.etat] : null;
  if (!dessin) return INCONNU[y - 1][x] === 'X' ? [0.08, 0.16, 0.4] : NOIR;
  return dessin(t, donnees.nuit)(x, y - 1);
}
