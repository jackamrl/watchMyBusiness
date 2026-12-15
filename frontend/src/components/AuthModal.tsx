import React, { useState } from 'react';
import { Loader2, X } from 'lucide-react';
import { session } from '../services/boucle';

interface AuthModalProps {
  onConnecte: () => void;
  onClose: () => void;
}

/** Code d'accès du gérant, vérifié par le serveur. Consulter le tableau reste libre. */
export const AuthModal: React.FC<AuthModalProps> = ({ onConnecte, onClose }) => {
  const [code, setCode] = useState('');
  const [erreur, setErreur] = useState('');
  const [envoi, setEnvoi] = useState(false);

  const valider = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnvoi(true);
    setErreur('');
    try {
      await session.ouvrir(code);
      onConnecte();
    } catch (err) {
      setErreur((err as Error).message);
      setEnvoi(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" onClick={onClose}>
      <form
        onSubmit={valider}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.key === 'Escape' && onClose()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="titre-acces"
        className="w-full max-w-sm rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xl p-5 space-y-4"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id="titre-acces" className="text-lg font-bold text-slate-900 dark:text-white">Accès gérant</h2>
          <button type="button" onClick={onClose} aria-label="Fermer la connexion" className="text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 cursor-pointer">
            <X className="size-5" />
          </button>
        </div>
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Nécessaire pour ajouter un restaurant ou corriger un avis.
        </p>
        <label className="block text-sm font-semibold text-slate-700 dark:text-slate-300">
          Code d&apos;accès
          <input
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
            aria-invalid={!!erreur}
            className="mt-1 w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2.5 font-normal text-slate-900 dark:text-white"
          />
        </label>
        {erreur && <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">{erreur}</p>}
        <button
          type="submit"
          disabled={envoi}
          className="w-full flex items-center justify-center gap-2 rounded-xl bg-marque-800 hover:bg-marque-700 dark:bg-marque-600 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-60 cursor-pointer"
        >
          {envoi && <Loader2 className="size-4 animate-spin" />}
          Se connecter
        </button>
      </form>
    </div>
  );
};
