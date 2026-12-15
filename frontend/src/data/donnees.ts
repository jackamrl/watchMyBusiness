/**
 * Données du tableau de bord.
 *
 * Source principale : l'API locale `python -m nlp serveur-demo` (port 8010). Elle sert
 * plusieurs restaurants, classés en direct par NOTRE modèle NLP, et la boucle de
 * rétroaction (corrections → réentraînement → nouvelle version).
 * Mode cloud (VITE_API_MODE=cloud) : les vrais avis de BigQuery, servis par Cloud Run,
 * avec la bascule « Notre modèle / Gemini ». Le détail d'une semaine n'est demandé
 * qu'à son ouverture : chaque appel coûte des requêtes BigQuery.
 * Repli : `donnees-modele.json` (L'As du Fallafel seul), si l'API ne répond pas.
 *
 * Les exports `let` sont des liaisons vivantes : `appliquer()` les remplace et les
 * composants relisent les nouvelles valeurs au rendu suivant.
 */
import {
  Business,
  Category,
  Humeur,
  HumeurCount,
  Review,
  SentimentType,
  WeeklyTrendPoint,
} from '../types';
import brut from './donnees-modele.json';

const ENV = (import.meta as { env?: Record<string, string> }).env;

/** true : API Cloud Run (même origine, ou proxy Vite en développement). */
export const CLOUD = ENV?.VITE_API_MODE === 'cloud';
export const API = CLOUD ? '' : ENV?.VITE_API_URL ?? 'http://localhost:8010';

export type MoteurAnalyse = 'maison' | 'gemini';
export type Source = 'api' | 'cloud' | 'fichier';

interface ThemeBrut {
  theme: string;
  libelle: string;
  polarite: 'positif' | 'negatif' | 'neutre';
}

export type SentimentBrut = 'POSITIF' | 'NEGATIF' | 'NEUTRE' | 'MIXTE';

interface AvisBrut {
  review_id: string;
  etablissement_id?: string;
  date_avis: string;
  note: number | null;
  texte: string;
  source: string;
  sentiment: SentimentBrut;
  humeur: Humeur | null;
  confiance: number;
  a_verifier: boolean;
  themes: ThemeBrut[];
  corrige?: boolean;
  prediction_modele?: { sentiment: SentimentBrut; humeur: Humeur | null };
}

interface ClassementBrut {
  theme: string;
  libelle: string;
  occurrences: number;
  part: number;
  exemples: { extrait: string }[];
}

export interface RapportBrut {
  etablissement_id?: string;
  semaine_id: string;
  periode_debut: string;
  periode_fin: string;
  nb_avis: number;
  note_moyenne: number | null;
  nb_positif: number;
  nb_negatif: number;
  nb_neutre: number;
  nb_mixte: number;
  pct_positif: number;
  pct_negatif: number;
  pct_neutre: number;
  pct_mixte: number;
  nb_a_verifier: number;
  nb_corriges?: number;
  tendance: 'positive' | 'negative' | 'mitigee' | 'aucune';
  top_negatifs: ClassementBrut[];
  top_positifs: ClassementBrut[];
  humeurs: HumeurCount[];
  synthese: string;
  modele: string;
}

interface EtablissementBrut {
  etablissement_id: string;
  nom: string;
  metier?: string;
  type?: string;
  type_libelle?: string;
  ville?: string;
  synthetique?: boolean;
  nb_avis_total?: number;
  note_moyenne?: number | null;
  exactitude_modele?: { nb: number; sentiment: number; humeur: number } | null;
}

export interface Brut {
  etablissements: EtablissementBrut[];
  modele: { version: string; seuil_confiance: number };
  rapports: RapportBrut[];
  avis: AvisBrut[];
}

export interface Semaine {
  id: string;
  label: string;
  dates: string;
  nbAvis: number;
  isCurrent: boolean;
}

export interface JeuEtablissement {
  rapports: RapportBrut[]; // les plus récents d'abord
  semaines: Semaine[];
  avis: Review[];
  tendances: WeeklyTrendPoint[];
  dernierAvis: string;
  fiche: EtablissementBrut;
}

const NB_SEMAINES = 26; // proposées dans le sélecteur
const NB_SEMAINES_TENDANCE = 12; // affichées dans les courbes

const SENTIMENTS: Record<SentimentBrut, SentimentType> = {
  POSITIF: 'POSITIVE',
  NEGATIF: 'NEGATIVE',
  NEUTRE: 'NEUTRAL',
  MIXTE: 'MIXED',
};

/** Les 8 thèmes de la taxonomie « restaurant » utilisée par le modèle. */
export const THEMES_RESTAURANT = [
  'Qualité de la cuisine',
  'Attente',
  'Service et accueil',
  'Prix',
  'Cadre et ambiance',
  'Hygiène',
  'Régularité',
  'Vente à emporter',
];

export const CATEGORIES: Category[] = [
  {
    id: 'restaurants',
    label: 'Restaurants',
    icon: '🍽️',
    description: 'Restauration rapide et tables traditionnelles',
    themes: THEMES_RESTAURANT,
  },
];

const FICHES_CONNUES: Record<string, Partial<Business>> = {
  'as-du-fallafel': {
    city: 'Paris 4e (Le Marais)',
    rating: 4.3,
    totalReviews: 14741,
    address: '34 Rue des Rosiers, 75004 Paris',
  },
};

const moisCourt = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' });

export let MODELE: Brut['modele'] = { version: '', seuil_confiance: 0 };
export let BUSINESSES: Business[] = [];
export let SOURCE: Source = 'fichier';
export let MOTEUR: MoteurAnalyse = 'maison';
let JEUX: Record<string, JeuEtablissement> = {};

/** Cloud : l'avis garde le même numéro quel que soit l'ordre de chargement des semaines. */
const numeroStable = (id: string) =>
  [...id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 0) % 10000;

/** Google renvoie des « <br> » dans certains avis : on les rend comme des retours à la ligne. */
const sansBalises = (texte: string) => texte.replace(/<br\s*\/?>/gi, '\n');

function construireJeu(fiche: EtablissementBrut, donnees: Brut, defaut: string): JeuEtablissement {
  const id = fiche.etablissement_id;
  const rapports = donnees.rapports
    .filter((r) => (r.etablissement_id ?? defaut) === id)
    .sort((a, b) => b.periode_debut.localeCompare(a.periode_debut))
    .slice(0, NB_SEMAINES);
  const semaines = rapports.map((r, i) => ({
    id: r.semaine_id,
    label: `Semaine ${r.semaine_id}`,
    dates: `Du ${moisCourt(r.periode_debut)} au ${moisCourt(r.periode_fin)}`,
    nbAvis: r.nb_avis,
    isCurrent: i === 0,
  }));
  const semaineDe = (iso: string) =>
    rapports.find((r) => r.periode_debut <= iso && iso <= r.periode_fin)?.semaine_id;
  const brutsEtab = donnees.avis.filter((a) => (a.etablissement_id ?? defaut) === id);
  const avis: Review[] = brutsEtab
    .filter((a) => semaineDe(a.date_avis))
    .sort((a, b) => a.date_avis.localeCompare(b.date_avis))
    .map((a, i) => ({
      avis_id: a.review_id,
      date: `${a.date_avis}T12:00:00`,
      semaine_id: semaineDe(a.date_avis)!,
      client_id: `AV-${String(CLOUD ? numeroStable(a.review_id) : i + 1).padStart(4, '0')}`,
      etablissement_id: id,
      note_google: a.note ?? 0,
      texte: sansBalises(a.texte),
      sentiment: SENTIMENTS[a.sentiment],
      score: a.confiance,
      themes: a.themes.map((t) => t.libelle),
      themes_detail: a.themes.map((t) => ({ libelle: t.libelle, polarite: t.polarite })),
      humeur: a.humeur,
      a_verifier: a.a_verifier,
      source: a.source,
      corrige: a.corrige,
      prediction_modele: a.prediction_modele
        ? { sentiment: SENTIMENTS[a.prediction_modele.sentiment], humeur: a.prediction_modele.humeur }
        : undefined,
    }));
  const recents = rapports.slice(0, NB_SEMAINES_TENDANCE);
  const plusieursAnnees = new Set(recents.map((r) => r.semaine_id.slice(0, 4))).size > 1;
  return {
    rapports,
    semaines,
    avis,
    tendances: [...recents].reverse().map((r) => ({
      semaine_id: r.semaine_id,
      label: plusieursAnnees ? `${r.semaine_id.slice(5)} ${r.semaine_id.slice(0, 4)}` : r.semaine_id.slice(5),
      pct_positifs: r.nb_avis ? r.pct_positif : null,
      pct_negatifs: r.nb_avis ? r.pct_negatif : null,
      nb_avis: r.nb_avis,
    })),
    dernierAvis: brutsEtab.reduce((max, a) => (a.date_avis > max ? a.date_avis : max), ''),
    fiche,
  };
}

/** Remplace toutes les données (au chargement, puis à chaque rafraîchissement). */
export function appliquer(donnees: Brut, source: Source): void {
  const defaut = donnees.etablissements[0]?.etablissement_id ?? 'as-du-fallafel';
  MODELE = donnees.modele;
  SOURCE = source;
  JEUX = Object.fromEntries(
    donnees.etablissements.map((f) => [f.etablissement_id, construireJeu(f, donnees, defaut)]),
  );
  BUSINESSES = donnees.etablissements.map((f) => ({
    id: f.etablissement_id,
    name: f.nom,
    category: 'restaurants',
    city: f.ville ?? 'Paris',
    rating: f.note_moyenne ?? FICHES_CONNUES[f.etablissement_id]?.rating ?? 0,
    totalReviews: FICHES_CONNUES[f.etablissement_id]?.totalReviews ?? f.nb_avis_total ?? 0,
    address: FICHES_CONNUES[f.etablissement_id]?.address ?? '',
    ...FICHES_CONNUES[f.etablissement_id],
    typeLibelle: f.type_libelle,
    synthetique: !!f.synthetique,
    exactitude: f.exactitude_modele ?? null,
  }));
}

export function jeu(etablissementId: string): JeuEtablissement | undefined {
  return JEUX[etablissementId];
}

/** Semaine affichée à l'ouverture : la dernière complète, comme le rapport du lundi. */
export function semaineParDefaut(etablissementId: string): string | undefined {
  const j = JEUX[etablissementId];
  const aujourdhui = new Date().toLocaleDateString('sv-SE'); // AAAA-MM-JJ, heure locale
  return (j?.rapports.find((r) => r.periode_fin < aujourdhui) ?? j?.rapports[0])?.semaine_id;
}

/* ---------------------------------------------------------------------- */
/* Mode cloud : BigQuery via Cloud Run                                     */
/* ---------------------------------------------------------------------- */

let brutCloud: Brut | null = null;
let semainesChargees = new Map<string, Promise<void>>();

async function lireCloud<T>(chemin: string, params: Record<string, string>, moteur: MoteurAnalyse): Promise<T> {
  const r = await fetch(`${chemin}?${new URLSearchParams({ ...params, moteur })}`);
  if (!r.ok) throw new Error(`API ${r.status} sur ${chemin}`);
  return r.json() as Promise<T>;
}

async function chargerDepuisCloud(moteur: MoteurAnalyse): Promise<boolean> {
  try {
    const { etablissements } = await lireCloud<{ etablissements: EtablissementBrut[] }>(
      '/api/etablissements', {}, moteur);
    const listes = await Promise.all(etablissements.map(async (e) => {
      const { rapports } = await lireCloud<{ rapports: RapportBrut[] }>(
        '/api/rapports', { etablissement: e.etablissement_id, limite: '26' }, moteur);
      return rapports
        .filter((r) => r.nb_avis > 0)
        .map((r) => ({
          ...r, etablissement_id: e.etablissement_id, top_negatifs: [], top_positifs: [], humeurs: [],
        }));
    }));
    const rapports = listes.flat();
    const version = moteur === 'gemini'
      ? 'Gemini'
      : (rapports[0] as { version_prompt?: string } | undefined)?.version_prompt ?? 'maison';
    brutCloud = { etablissements, rapports, avis: [], modele: { version, seuil_confiance: 0.92 } };
    semainesChargees = new Map();
    MOTEUR = moteur;
    appliquer(brutCloud, 'cloud');
    return true;
  } catch {
    return false;
  }
}

/** Cloud : détail du rapport et avis d'une semaine, une seule fois. Sans effet ailleurs. */
export function completerSemaine(etab: string, semaine_id: string): Promise<void> {
  const donnees = brutCloud;
  if (SOURCE !== 'cloud' || !donnees) return Promise.resolve();
  const cle = `${etab}/${semaine_id}`;
  const deja = semainesChargees.get(cle);
  if (deja) return deja;
  const charges = semainesChargees;
  const promesse = (async () => {
    const r = await lireCloud<RapportBrut>(
      `/api/rapports/${encodeURIComponent(semaine_id)}`, { etablissement: etab }, MOTEUR);
    const { avis } = await lireCloud<{ avis: AvisBrut[] }>(
      '/api/avis', { etablissement: etab, debut: r.periode_debut, fin: r.periode_fin }, MOTEUR);
    if (donnees !== brutCloud) return; // moteur changé ou données rafraîchies entre-temps
    donnees.rapports = donnees.rapports.map((x) =>
      x.etablissement_id === etab && x.semaine_id === semaine_id ? { ...x, ...r } : x);
    donnees.avis = donnees.avis.concat(avis.map((a) => ({
      ...a,
      etablissement_id: etab,
      confiance: a.confiance ?? 0,
      source: a.review_id.startsWith('tripadvisor-') ? 'TripAdvisor' : 'Google',
    })));
    appliquer(donnees, 'cloud');
  })();
  charges.set(cle, promesse);
  promesse.catch(() => charges.delete(cle)); // un échec pourra être retenté
  return promesse;
}

/** Données servies par l'API (locale ou cloud) ; `false` si elle ne répond pas. */
export async function chargerDepuisApi(moteur: MoteurAnalyse = MOTEUR): Promise<boolean> {
  if (CLOUD) return chargerDepuisCloud(moteur);
  try {
    const r = await fetch(`${API}/api/demo/tableau`);
    if (!r.ok) return false;
    appliquer((await r.json()) as Brut, 'api');
    return true;
  } catch {
    return false;
  }
}

appliquer(brut as unknown as Brut, 'fichier');
