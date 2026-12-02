import React, { useEffect, useState } from 'react';
import { Loader2, Store, X } from 'lucide-react';
import { boucle, TypeRestaurant } from '../services/boucle';

interface AjoutRestaurantModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCree: (etablissementId: string, nbAvis: number, typeLibelle: string) => void;
}

/** Nouveau restaurant : ses avis sont générés puis classés par notre modèle, en direct. */
export const AjoutRestaurantModal: React.FC<AjoutRestaurantModalProps> = ({ isOpen, onClose, onCree }) => {
  const [types, setTypes] = useState<TypeRestaurant[]>([]);
  const [type, setType] = useState('auto');
  const [detecte, setDetecte] = useState<string | null>(null);
  const [nom, setNom] = useState('');
  const [ville, setVille] = useState('Paris');
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen && !types.length) {
      boucle.types().then(setTypes).catch(() => setTypes([]));
    }
  }, [isOpen, types.length]);

  // Type de cuisine déduit du nom pendant la saisie (« O'Tacos » → Tacos)
  useEffect(() => {
    if (!isOpen || type !== 'auto' || nom.trim().length < 2) {
      setDetecte(null);
      return;
    }
    const minuteur = window.setTimeout(() => {
      boucle.detecterType(nom.trim()).then((r) => setDetecte(r.libelle)).catch(() => setDetecte(null));
    }, 250);
    return () => window.clearTimeout(minuteur);
  }, [nom, type, isOpen]);

  if (!isOpen) return null;

  const suggestion = type === 'auto' ? "O'Tacos" : types.find((t) => t.type === type)?.nom ?? '';

  const valider = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnCours(true);
    setErreur(null);
    try {
      const r = await boucle.ajouterEtablissement(nom.trim() || suggestion, type, ville.trim() || 'Paris');
      onCree(r.etablissement_id, r.nb_avis, r.type_libelle);
      setNom('');
      onClose();
    } catch (err) {
      setErreur((err as Error).message);
    } finally {
      setEnCours(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/50 p-4" onClick={onClose}>
      <form
        onSubmit={valider}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xl p-5 space-y-4"
      >
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-2">
            <Store className="w-5 h-5 text-emerald-600" />
            <h2 className="text-base font-extrabold text-slate-900 dark:text-white">Ajouter un restaurant</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Fermer" className="text-slate-400 hover:text-slate-700 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Démo sans collecte : des avis réalistes sont générés sur 26 semaines d'après le nom et le type
          du restaurant, puis classés par notre modèle. Ils sont signalés « Démo » dans le tableau de bord.
        </p>

        <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
          Type de restaurant
          <select
            value={type}
            onChange={(e) => setType(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2 text-sm font-normal"
          >
            <option value="auto">D'après le nom (recommandé)</option>
            {types.map((t) => (
              <option key={t.type} value={t.type}>{t.libelle}</option>
            ))}
          </select>
        </label>
        <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
          Nom
          <input
            value={nom}
            onChange={(e) => setNom(e.target.value)}
            placeholder={suggestion}
            maxLength={60}
            className="mt-1 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2 text-sm font-normal"
          />
          {detecte && (
            <span className="block mt-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
              Type détecté : {detecte}
            </span>
          )}
        </label>
        <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
          Ville
          <input
            value={ville}
            onChange={(e) => setVille(e.target.value)}
            maxLength={40}
            className="mt-1 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2 text-sm font-normal"
          />
        </label>

        {erreur && <p className="text-xs text-rose-700">{erreur}</p>}

        <button
          type="submit"
          disabled={enCours}
          className="w-full flex items-center justify-center gap-2 py-2 rounded-xl text-sm font-bold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 cursor-pointer"
        >
          {enCours && <Loader2 className="w-4 h-4 animate-spin" />}
          {enCours ? 'Génération et analyse…' : 'Créer et analyser les avis'}
        </button>
      </form>
    </div>
  );
};
