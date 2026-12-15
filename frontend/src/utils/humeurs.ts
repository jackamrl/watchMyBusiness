import { Angry, Annoyed, Frown, Laugh, LucideIcon, Meh, Smile } from 'lucide-react';
import { Humeur } from '../types';

/** Les 6 humeurs prédites par notre modèle, de la plus positive à la plus négative. */
export const HUMEURS: Record<Humeur, { libelle: string; icone: LucideIcon; couleur: string }> = {
  joie: { libelle: 'Joie', icone: Laugh, couleur: '#047857' },
  satisfaction: { libelle: 'Satisfaction', icone: Smile, couleur: '#34a37c' },
  neutre: { libelle: 'Neutre', icone: Meh, couleur: '#8b8396' },
  deception: { libelle: 'Déception', icone: Frown, couleur: '#d97706' },
  frustration: { libelle: 'Frustration', icone: Annoyed, couleur: '#dc5a1c' },
  colere: { libelle: 'Colère', icone: Angry, couleur: '#be123c' },
};

export const ORDRE_HUMEURS: Humeur[] = ['joie', 'satisfaction', 'neutre', 'deception', 'frustration', 'colere'];
