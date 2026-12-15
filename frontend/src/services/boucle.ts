/* Boucle de rétroaction.
 * - Démo locale : python -m nlp serveur-demo → /api/demo/*
 * - Cloud (VITE_API_MODE=cloud) → /api/corrections et /api/boucle
 */
import { API, CLOUD, SentimentBrut } from '../data/donnees';
import { Humeur } from '../types';

export interface Validation {
  f1_sentiment?: number;
  f1_humeur?: number;
  f1_themes?: number;
}

export interface Entrainement {
  numero: number;
  date: string;
  version: string;
  nb_corrections: number;
  apprises_avant?: number; // non mesuré par le job cloud
  apprises_apres?: number;
  validation_avant: Validation | null;
  validation_apres: Validation | null;
  moyenne_avant: number | null;
  moyenne_apres: number | null;
  accepte: boolean;
  duree_s: number;
  raison?: string;
}

export interface EtatBoucle {
  version: string;
  nb_corrections: number;
  nb_en_attente: number;
  seuil_auto: number;
  auto: boolean;
  en_cours: { debut: string; nb_corrections?: number } | null;
  erreur: string | null;
  dernier: Entrainement | null;
  historique: Entrainement[];
}

export interface ReponseWatchy {
  texte: string;
  citations: string[];
  actions: string[];
  moteur: 'maison' | 'gemini' | 'repli';
  comprehension: { intention: string; theme?: string; confiance: number; sur: boolean };
  duree_ms: number;
}

export interface EtatWatchy {
  modele: string | null;
  seuil: number | null;
  gemini: boolean;
  modele_gemini: string;
}

export interface TypeRestaurant {
  type: string;
  libelle: string;
  nom: string;
}

async function appel<T>(url: string, corps?: unknown): Promise<T> {
  const r = await fetch(url, corps === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corps),
  });
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw new Error(typeof detail.detail === 'string' ? detail.detail : `Erreur ${r.status}`);
  }
  return r.json() as Promise<T>;
}

/** BigQuery renvoie les scores de validation en texte JSON : on les relit. */
const validation = (v: Validation | string | null | undefined): Validation | null =>
  typeof v === 'string' ? (JSON.parse(v) as Validation) : v ?? null;
const normaliserEntrainement = (e: Entrainement): Entrainement => ({
  ...e,
  validation_avant: validation(e.validation_avant),
  validation_apres: validation(e.validation_apres),
});
const normaliser = <T extends EtatBoucle>(e: T): T => ({
  ...e,
  dernier: e.dernier && normaliserEntrainement(e.dernier),
  historique: e.historique.map(normaliserEntrainement),
});

/** Accès gérant : un cookie signé, posé par le serveur. La démo locale n'en a pas besoin. */
export const session = {
  etat: () => (CLOUD ? appel<{ connecte: boolean }>('/api/session') : Promise.resolve({ connecte: true })),
  ouvrir: (code: string) => appel<{ connecte: boolean }>('/api/session', { code }),
  fermer: () => fetch('/api/session', { method: 'DELETE' }),
};

const base = () => (CLOUD ? '' : `${API}/api/demo`);

export const boucle = {
  etat: () => appel<EtatBoucle>(CLOUD ? '/api/boucle' : `${base()}/etat`).then(normaliser),
  types: () => appel<TypeRestaurant[]>(`${base()}/types`),
  detecterType: (nom: string) =>
    appel<{ type: string; libelle: string }>(`${base()}/detecter-type?nom=${encodeURIComponent(nom)}`),
  corriger: (review_id: string, sentiment: SentimentBrut, humeur: Humeur, extra?: {
    etablissement_id?: string; texte?: string; prediction?: { sentiment?: string; humeur?: string | null };
  }) =>
    CLOUD
      ? appel<EtatBoucle>('/api/corrections', {
          review_id,
          etablissement_id: extra?.etablissement_id ?? 'as-du-fallafel',
          texte: extra?.texte,
          sentiment,
          humeur,
          prediction: extra?.prediction,
        }).then(normaliser)
      : appel<EtatBoucle>(`${base()}/corrections`, { review_id, sentiment, humeur }),
  simuler: (etablissement_id: string, nb = 10) =>
    appel<EtatBoucle & { corriges: number }>(`${base()}/simuler-corrections`, { etablissement_id, nb }),
  reentrainer: () =>
    CLOUD
      ? appel<EtatBoucle & { lance: boolean }>('/api/boucle/reentrainer', {})
      : appel<EtatBoucle & { lance: boolean }>(`${base()}/reentrainer`, {}),
  reinitialiser: () => appel<EtatBoucle>(`${base()}/reinitialiser`, {}),
  ajouterEtablissement: (nom: string, type: string, ville: string) =>
    appel<{ etablissement_id: string; nb_avis: number; type_libelle: string }>(`${base()}/etablissements`, {
      nom, type, ville,
    }),
  /** Cloud : vrai établissement → BigQuery + collecte Apify immédiate. */
  ajouterEtablissementCloud: (donnees: {
    nom: string;
    url_maps: string;
    metier?: string;
    email_manager?: string;
    max_avis?: number;
  }) =>
    appel<{
      etablissement_id: string;
      nom: string;
      message: string;
      collecte_lancee: boolean;
      jobs: string[];
    }>('/api/etablissements', {
      nom: donnees.nom,
      url_maps: donnees.url_maps,
      metier: donnees.metier ?? 'restaurant',
      email_manager: donnees.email_manager ?? '',
      max_avis: donnees.max_avis ?? 100,
      collecter: true,
    }),
  watchy: (etablissement_id: string, semaine_id: string, question: string) =>
    appel<ReponseWatchy>(CLOUD ? '/api/watchy' : `${base()}/watchy`, { etablissement_id, semaine_id, question }),
  watchyEtat: () => appel<EtatWatchy>(`${base()}/watchy/etat`),
  ajouterAvis: (etablissement_id: string, texte: string, note: number | null) =>
    appel<{ sentiment: SentimentBrut; humeur: Humeur; confiance: number }>(`${base()}/avis`, {
      etablissement_id, texte, note,
    }),
};
