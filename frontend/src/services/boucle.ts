/* Appels à l'API locale (python -m nlp serveur-demo) : restaurants, avis en direct et
 * boucle de rétroaction sur notre modèle. */
import { API, SentimentBrut } from '../data/donnees';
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
  apprises_avant: number;
  apprises_apres: number;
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
  en_cours: { debut: string; nb_corrections: number } | null;
  erreur: string | null;
  dernier: Entrainement | null;
  historique: Entrainement[];
}

export interface TypeRestaurant {
  type: string;
  libelle: string;
  nom: string;
}

async function appel<T>(chemin: string, corps?: unknown): Promise<T> {
  const r = await fetch(`${API}/api/demo${chemin}`, corps === undefined ? undefined : {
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

export const boucle = {
  etat: () => appel<EtatBoucle>('/etat'),
  types: () => appel<TypeRestaurant[]>('/types'),
  detecterType: (nom: string) =>
    appel<{ type: string; libelle: string }>(`/detecter-type?nom=${encodeURIComponent(nom)}`),
  corriger: (review_id: string, sentiment: SentimentBrut, humeur: Humeur) =>
    appel<EtatBoucle>('/corrections', { review_id, sentiment, humeur }),
  simuler: (etablissement_id: string, nb = 10) =>
    appel<EtatBoucle & { corriges: number }>('/simuler-corrections', { etablissement_id, nb }),
  reentrainer: () => appel<EtatBoucle & { lance: boolean }>('/reentrainer', {}),
  reinitialiser: () => appel<EtatBoucle>('/reinitialiser', {}),
  ajouterEtablissement: (nom: string, type: string, ville: string) =>
    appel<{ etablissement_id: string; nb_avis: number; type_libelle: string }>('/etablissements', {
      nom, type, ville,
    }),
  ajouterAvis: (etablissement_id: string, texte: string, note: number | null) =>
    appel<{ sentiment: SentimentBrut; humeur: Humeur; confiance: number }>('/avis', {
      etablissement_id, texte, note,
    }),
};
