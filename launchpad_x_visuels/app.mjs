// Joue les visuels de visuels.mjs sur le Launchpad X, à travers l'app « Launchpad X ».
// Tout passe par MQTT : cette app n'ouvre jamais le port MIDI.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import mqtt from 'mqtt';
import meteo from './meteo.mjs';
import VISUELS from './visuels.mjs';

const AUCUN = 'Aucun';
const METEO = 'Météo';
const IMAGES_PAR_SECONDE = 25;
// Réglages des couleurs, de 0 à 100 %, présentés comme des curseurs dans HA. À 0, les
// couleurs sont exactement celles des visuels.
const CURSEURS = {
  vividness: { cle: 'eclat', nom: 'Éclat des visuels', icone: 'mdi:palette', valeur: 60 },
  background: { cle: 'fonds', nom: 'Fonds des visuels', icone: 'mdi:brightness-6', valeur: 70 },
};
const NOIR = [0, 0, 0];
const SUPERVISOR_MQTT = 'http://supervisor/services/mqtt';

const env = process.env;
const dossier = env.DATA_DIR || '/data';
const parNom = new Map(VISUELS.map(([nom, , couleur]) => [nom, couleur]));

const log = (niveau, texte) =>
  console.log(`${new Date().toTimeString().slice(0, 8)} ${niveau} ${texte}`);
const attendre = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const minuteur = (ms) => AbortSignal.timeout(ms);
const vrai = (texte) => /^(1|true|yes|on|oui)$/i.test((texte ?? '').trim());

async function lireJson(fichier) {
  try {
    return JSON.parse(await readFile(`${dossier}/${fichier}`, 'utf8')) ?? {};
  } catch (err) {
    if (err.code !== 'ENOENT') log('WARNING', `${fichier} illisible, ignoré : ${err.message}`);
    return {};
  }
}

async function reglagesMqtt() {
  if (env.MQTT_HOST) {
    const tls = vrai(env.MQTT_TLS);
    return {
      protocol: tls ? 'mqtts' : 'mqtt',
      host: env.MQTT_HOST,
      port: Number(env.MQTT_PORT) || (tls ? 8883 : 1883),
      username: env.MQTT_USERNAME || undefined,
      password: env.MQTT_PASSWORD || undefined,
      rejectUnauthorized: !vrai(env.MQTT_TLS_INSECURE),
      ca: env.MQTT_CA_FILE ? await readFile(env.MQTT_CA_FILE) : undefined,
    };
  }
  if (!env.SUPERVISOR_TOKEN) {
    log('ERROR', 'Aucun broker MQTT : sans le Supervisor, définissez MQTT_HOST');
    process.exit(1);
  }
  for (;;) {
    try {
      const reponse = await fetch(SUPERVISOR_MQTT, {
        headers: { Authorization: `Bearer ${env.SUPERVISOR_TOKEN}` },
        signal: minuteur(5000),
      });
      if (!reponse.ok) throw new Error(`HTTP ${reponse.status}`);
      const { data } = await reponse.json();
      return {
        protocol: data.ssl ? 'mqtts' : 'mqtt',
        host: data.host,
        port: data.port,
        username: data.username,
        password: data.password,
        rejectUnauthorized: false, // joint par son nom interne, absent de son certificat
      };
    } catch (err) {
      log('WARNING', `Pas de broker MQTT (${err.message}). Mosquitto broker est-il démarré ?`);
      await attendre(10_000);
    }
  }
}

const borner = (v) => Math.max(0, Math.min(1, v)) || 0; // NaN donne 0
const octet = (v) => Math.round(v * 255);

/** Rend une couleur plus vive. Les visuels sont pensés pour un écran : sur les LED, leurs
 * couleurs moyennes paraissent sombres et délavées, et leurs fonds disparaissent dès que la
 * pièce est éclairée. `force` agit sur les premières, `fonds` sur les seconds, de 0 à 1. */
function raviver(couleur, force, fonds) {
  const [r, g, b] = couleur.map(borner);
  const origine = Math.max(r, g, b);
  if (origine === 0) return NOIR;
  // Remonte les tons sombres, de moins en moins à mesure qu'ils s'éclaircissent : le relief
  // d'une flamme ou d'une vague reste. Avec 0,7, un fond à 6 % passe à 19 %.
  const remonte = origine ** (1 - 0.65 * fonds) - origine;
  const niveau = origine + remonte * (1 - origine) ** 2;
  // Plus de lumière, sauf dans ce qui reste presque noir, pour garder du contraste.
  const s = borner((niveau - 0.04) / 0.16);
  const plusClair = 1 - (1 - niveau) ** (1 + 2 * force);
  const cible = niveau + (plusClair - niveau) * s * s * (3 - 2 * s);
  // Plus de saturation : les canaux les plus faibles baissent, le plus fort reste.
  return [r, g, b].map((v) => cible * (v / origine) ** (1 + 1.2 * force));
}

const pourcentage = (v) => typeof v === 'number' && v >= 0 && v <= 100;

/** Une image pour `frame/set` : 81 couleurs, rangée par rangée depuis le haut à gauche. */
function image(couleur) {
  const leds = [];
  for (let y = 0; y < 9; y++) for (let x = 0; x < 9; x++) leds.push(couleur(x, y));
  return JSON.stringify(leds);
}
const IMAGE_NOIRE = image(() => NOIR);

// Arrêt demandé avant la connexion : il n'y a encore rien à éteindre.
let arreter = () => process.exit(0);
for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, () => arreter());

const options = await lireJson('options.json');
const prefixe = env.TOPIC_PREFIX || options.topic_prefix || 'launchpad_x';
const decouverte = env.DISCOVERY_PREFIX || options.discovery_prefix || 'homeassistant';
const noeud = prefixe.replace(/[^A-Za-z0-9_-]/g, '_');

log('INFO', `Visuels Launchpad X ${env.APP_VERSION || 'dev'} : ${VISUELS.length} visuels`);

// --- Météo : lue dans Home Assistant, seulement pendant que son visuel joue ---

const api = env.HA_URL
  ? { url: `${env.HA_URL.replace(/\/+$/, '')}/api`, jeton: env.HA_TOKEN }
  : env.SUPERVISOR_TOKEN && { url: 'http://supervisor/core/api', jeton: env.SUPERVISOR_TOKEN };
let entiteMeteo = env.WEATHER_ENTITY || options.weather_entity || '';
let temps; // voir meteo.mjs
let prochaineMeteo = 0;
let problemeMeteo = '';

async function lireEtat(entite = '') {
  const reponse = await fetch(`${api.url}/states${entite && `/${entite}`}`, {
    headers: { Authorization: `Bearer ${api.jeton}` },
    signal: minuteur(10_000),
  });
  if (!reponse.ok) throw new Error(`${entite || 'Home Assistant'} : HTTP ${reponse.status}`);
  return reponse.json();
}

async function trouverMeteo() {
  const toutes = (await lireEtat()).filter((e) => e.entity_id.startsWith('weather.'));
  const trouvee = toutes.find((e) => e.state !== 'unavailable' && e.state !== 'unknown') ?? toutes[0];
  if (!trouvee) throw new Error('aucune entité weather.* dans Home Assistant');
  const autres = toutes.length > 1 ? ` (${toutes.length} disponibles, voir l'option weather_entity)` : '';
  log('INFO', `Météo lue dans ${trouvee.entity_id}${autres}`);
  return trouvee.entity_id;
}

async function actualiserMeteo() {
  prochaineMeteo = performance.now() + 60_000;
  try {
    if (!api) throw new Error('sans le Supervisor, définissez HA_URL et HA_TOKEN');
    entiteMeteo ||= await trouverMeteo();
    const { state, attributes } = await lireEtat(entiteMeteo);
    const soleil = await lireEtat('sun.sun').catch(() => null);
    const { temperature, temperature_unit: unite } = attributes;
    const degres = unite === '°F' && temperature != null ? (temperature - 32) / 1.8 : temperature;
    temps = { etat: state, degres, nuit: soleil?.state === 'below_horizon' };
    problemeMeteo = '';
  } catch (err) {
    temps ??= null; // une météo un peu ancienne vaut mieux que rien
    if (temps === null) prochaineMeteo = performance.now() + 10_000;
    if (err.message !== problemeMeteo) log('WARNING', `Météo indisponible : ${err.message}`);
    problemeMeteo = err.message;
  }
}

// Remplace la démonstration du même nom.
if (parNom.has(METEO)) parNom.set(METEO, (x, y, t) => meteo(x, y, t, temps));

const etat = await lireJson('state.json');
let choisi = parNom.has(etat.visuel) ? etat.visuel : AUCUN;
for (const curseur of Object.values(CURSEURS)) {
  if (pourcentage(etat[curseur.cle])) curseur.valeur = etat[curseur.cle];
}
let debut = performance.now();
let derniere = ''; // dernière image envoyée
let allumer = false; // rallumer le Launchpad à la prochaine image visible
const present = { status: false, connected: false }; // le pont, et le Launchpad

const client = mqtt.connect({
  ...(await reglagesMqtt()),
  clientId: `launchpad-x-visuels-${Math.random().toString(16).slice(2, 10)}`,
  keepalive: 30,
  reconnectPeriod: 5000,
  queueQoSZero: false, // hors ligne, une image en retard ne sert à rien
  resubscribe: false,
  will: { topic: `${prefixe}/visual/status`, payload: 'offline', qos: 1, retain: true },
});

const publier = (sujet, contenu, retain = false) =>
  client.publish(`${prefixe}/${sujet}`, contenu, { retain, qos: retain ? 1 : 0 });

let ecriture = Promise.resolve();
function enregistrer() {
  const reglages = Object.values(CURSEURS).map(({ cle, valeur }) => [cle, valeur]);
  const contenu = JSON.stringify({ visuel: choisi, ...Object.fromEntries(reglages) });
  ecriture = ecriture
    .then(() => mkdir(dossier, { recursive: true }))
    .then(() => writeFile(`${dossier}/state.json`, contenu))
    .catch((err) => log('WARNING', `Réglages non enregistrés : ${err.message}`));
}

function choisir(nom) {
  choisi = nom;
  debut = performance.now();
  derniere = '';
  prochaineMeteo = 0;
  log('INFO', `Visuel : ${nom}`);
  publier('visual/state', nom, true);
  enregistrer();
}

/** Arrête le visuel et laisse la grille d'une seule couleur. L'envoyer ici aussi, même
 * si le pont l'a déjà fait, efface une image partie juste avant l'arrêt. */
function arreterVisuel(couleur) {
  choisir(AUCUN);
  allumer = false;
  publier('frame/set', image(() => couleur));
}

function surChoix(texte) {
  if (texte === AUCUN) {
    arreterVisuel(NOIR);
  } else if (parNom.has(texte)) {
    choisir(texte);
    allumer = true;
  } else {
    log('WARNING', `Visuel inconnu : ${texte}`);
  }
}

function surCurseur(id, texte) {
  const curseur = CURSEURS[id];
  const valeur = texte.trim() === '' ? NaN : Number(texte);
  if (!pourcentage(valeur)) {
    log('WARNING', `${curseur.nom} : valeur invalide « ${texte} » (attendu : de 0 à 100)`);
    return;
  }
  curseur.valeur = valeur;
  log('INFO', `${curseur.nom} : ${valeur} %`);
  publier(`visual/${id}/state`, String(valeur), true);
  enregistrer();
}

/** Une couleur choisie sur la lumière principale remplace le visuel. */
function surLumiere(texte) {
  let ordre;
  try {
    ordre = JSON.parse(texte);
  } catch {
    return; // le pont le signale déjà
  }
  const { r, g, b } = ordre?.color ?? {};
  const valide = [r, g, b].every((v) => Number.isInteger(v) && v >= 0 && v <= 255);
  if (valide && ordre.state !== 'OFF' && ordre.brightness !== 0) arreterVisuel([r, g, b]);
}

client.on('message', (sujet, contenu, paquet) => {
  const nom = sujet.slice(prefixe.length + 1);
  const texte = contenu.toString();
  if (nom in present) {
    present[nom] = texte === 'online' || texte === 'ON';
    derniere = ''; // le pont a pu redémarrer : l'image est à renvoyer
  } else if (paquet.retain) {
    // Rejouée à chaque connexion, elle écraserait un choix plus récent.
    log('WARNING', `Commande retenue ignorée sur ${sujet} : publiez sans « retain »`);
  } else if (nom === 'visual/set') {
    surChoix(texte);
  } else if (/^visual\/\w+\/set$/.test(nom)) {
    surCurseur(nom.split('/')[1], texte);
  } else if (choisi !== AUCUN) {
    if (nom === 'clear') arreterVisuel(NOIR);
    else surLumiere(texte);
  }
});

client.on('connect', () => {
  log('INFO', `Connecté au broker MQTT, préfixe ${prefixe}`);
  derniere = '';
  present.status = present.connected = false; // le broker les renvoie à l'abonnement
  const curseurs = Object.keys(CURSEURS).map((id) => `visual/${id}/set`);
  const sujets = ['visual/set', ...curseurs, 'light/set', 'clear', 'status', 'connected'];
  client.subscribe(sujets.map((sujet) => `${prefixe}/${sujet}`));
  const commun = {
    availability: [{ topic: `${prefixe}/visual/status` }, { topic: `${prefixe}/status` }],
    availability_mode: 'all',
    // Le même appareil que l'app « Launchpad X » : HA les réunit sur une seule page.
    device: {
      identifiers: [noeud],
      name: 'Launchpad X',
      manufacturer: 'Novation',
      model: 'Launchpad X',
    },
    origin: {
      name: 'Launchpad X Visuels (app)',
      sw_version: env.APP_VERSION || 'dev',
      support_url: 'https://github.com/kelbertpaul/launchpad-ha-mqtt',
    },
  };
  const annoncer = (type, id, entite) =>
    client.publish(
      `${decouverte}/${type}/${noeud}/${id}/config`,
      JSON.stringify({ ...entite, unique_id: `${noeud}_${id}`, ...commun }),
      { retain: true, qos: 1 },
    );
  annoncer('select', 'visual', {
    name: 'Visuel',
    command_topic: `${prefixe}/visual/set`,
    state_topic: `${prefixe}/visual/state`,
    options: [AUCUN, ...parNom.keys()],
    icon: 'mdi:animation-play',
  });
  for (const [id, { nom, icone, valeur }] of Object.entries(CURSEURS)) {
    annoncer('number', `visual_${id}`, {
      name: nom,
      command_topic: `${prefixe}/visual/${id}/set`,
      state_topic: `${prefixe}/visual/${id}/state`,
      min: 0,
      max: 100,
      step: 5,
      mode: 'slider',
      unit_of_measurement: '%',
      icon: icone,
    });
    publier(`visual/${id}/state`, String(valeur), true);
  }
  publier('visual/state', choisi, true);
  publier('visual/status', 'online', true);
});

let derniereErreur = '';
client.on('error', (err) => {
  const erreur = err.message || err.code;
  if (erreur !== derniereErreur) log('WARNING', `Broker MQTT injoignable (${erreur}), je réessaie`);
  derniereErreur = erreur;
});

setInterval(() => {
  if (choisi === AUCUN || !client.connected || !present.status || !present.connected) return;
  if (choisi === METEO && performance.now() >= prochaineMeteo) actualiserMeteo();
  const t = (performance.now() - debut) / 1000;
  const force = CURSEURS.vividness.valeur / 100;
  const fonds = CURSEURS.background.valeur / 100;
  let suivante;
  try {
    const couleur = parNom.get(choisi);
    suivante = image((x, y) => raviver(couleur(x, y, t), force, fonds).map(octet));
  } catch (err) {
    log('ERROR', `Le visuel « ${choisi} » a une erreur, je l'arrête : ${err.message}`);
    arreterVisuel(NOIR);
    return;
  }
  if (suivante === derniere) return;
  derniere = suivante;
  publier('frame/set', suivante);
  if (allumer && suivante !== IMAGE_NOIRE) {
    // Après l'image : sans rien à montrer, le pont allumerait tout en blanc.
    publier('light/set', '{"state":"ON"}');
    allumer = false;
  }
}, 1000 / IMAGES_PAR_SECONDE);

arreter = () => {
  log('INFO', 'Arrêt');
  if (choisi !== AUCUN) publier('frame/set', IMAGE_NOIRE); // pas d'horloge figée
  choisi = AUCUN; // en mémoire seulement : le visuel reprend au prochain démarrage
  if (client.connected) publier('visual/status', 'offline', true);
  setTimeout(() => process.exit(0), 2000).unref();
  client.end(false, () => process.exit(0));
};
