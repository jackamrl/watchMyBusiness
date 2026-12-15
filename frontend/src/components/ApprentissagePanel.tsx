import React from 'react';
import { BrainCircuit, Loader2, RotateCcw, Sparkles, Wand2, CheckCircle2, XCircle } from 'lucide-react';
import { Business } from '../types';
import { EtatBoucle } from '../services/boucle';

interface ApprentissagePanelProps {
  etat: EtatBoucle | null;
  apiDisponible: boolean;
  business?: Business;
  occupe: boolean;
  onReentrainer: () => void;
  onSimuler: () => void;
  onReinitialiser?: () => void; // démo locale seulement
}

const pct = (x?: number | null) => (x == null ? '—' : `${Math.round(x * 100)} %`);
const f1 = (x?: number | null) => (x == null ? '—' : x.toFixed(2).replace('.', ','));

/** Boucle de rétroaction : le gérant corrige, notre modèle réapprend, le tableau se rafraîchit. */
export const ApprentissagePanel: React.FC<ApprentissagePanelProps> = ({
  etat,
  apiDisponible,
  business,
  occupe,
  onReentrainer,
  onSimuler,
  onReinitialiser,
}) => {
  if (!apiDisponible || !etat) {
    return (
      <section className="rounded-2xl bg-white dark:bg-slate-900 border border-dashed border-slate-300 dark:border-slate-700 p-4 sm:p-5">
        <div className="flex items-center gap-2">
          <BrainCircuit className="w-5 h-5 text-slate-400" />
          <h2 className="text-base font-extrabold text-slate-900 dark:text-white">Boucle d'apprentissage</h2>
        </div>
        <p className="text-xs text-slate-600 dark:text-slate-400 mt-2">
          Mode fichier : lancez l'API locale pour corriger les avis et réentraîner le modèle en direct.
        </p>
        <code className="mt-2 inline-block text-[11px] px-2 py-1 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200">
          python -m nlp serveur-demo
        </code>
      </section>
    );
  }

  const enCours = !!etat.en_cours;
  const progression = Math.min(100, Math.round((100 * etat.nb_en_attente) / Math.max(1, etat.seuil_auto)));
  const d = etat.dernier;

  return (
    <section className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-xs p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <BrainCircuit className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
            <h2 className="text-base font-extrabold text-slate-900 dark:text-white">Boucle d'apprentissage</h2>
          </div>
          <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">
            Vos corrections réentraînent notre modèle ; la nouvelle version n'est mise en service que si elle ne recule pas.
          </p>
        </div>
        <span className="text-[11px] font-mono font-bold px-2 py-1 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-800 dark:text-indigo-300">
          {etat.version}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mt-4">
        {/* Corrections en attente */}
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Corrections
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
            {etat.nb_en_attente}
            <span className="text-sm font-semibold text-slate-500"> / {etat.seuil_auto}</span>
          </div>
          <div className="h-1.5 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden mt-1.5">
            <div className="h-full bg-indigo-500 transition-all duration-500" style={{ width: `${progression}%` }} />
          </div>
          <div className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
            {etat.auto
              ? `réentraînement automatique à ${etat.seuil_auto} · ${etat.nb_corrections} au total`
              : `${etat.nb_corrections} au total · réentraînement manuel`}
          </div>
        </div>

        {/* Dernier entraînement */}
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Dernier réentraînement
          </div>
          {enCours ? (
            <div className="flex items-center gap-2 mt-2 text-sm font-bold text-indigo-700 dark:text-indigo-300">
              <Loader2 className="w-4 h-4 animate-spin" />
              En cours{etat.en_cours!.nb_corrections ? ` sur ${etat.en_cours!.nb_corrections} corrections` : ''}…
            </div>
          ) : d ? (
            <>
              <div className={`flex items-center gap-1.5 mt-1 text-sm font-extrabold ${d.accepte ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-700 dark:text-rose-400'}`}>
                {d.accepte ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
                {!d.accepte ? 'Version refusée' : d.version === etat.version ? `${d.version} en service` : `${d.version} acceptée, remplacée depuis`}
              </div>
              <div className="text-[11px] text-slate-700 dark:text-slate-300 mt-1 leading-relaxed">
                {d.apprises_apres == null
                  ? <>Corrections utilisées : <b>{d.nb_corrections}</b></>
                  : <>Corrections apprises : <b>{d.apprises_avant} → {d.apprises_apres}</b> / {d.nb_corrections}</>}
                <br />
                Validation F1 sentiment {f1(d.validation_avant?.f1_sentiment)} → {f1(d.validation_apres?.f1_sentiment)},
                humeur {f1(d.validation_avant?.f1_humeur)} → {f1(d.validation_apres?.f1_humeur)}
                <br />
                <span className="text-slate-500">{d.duree_s} s</span>
                {d.raison && <span className="block text-rose-700 dark:text-rose-400">{d.raison}</span>}
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-600 dark:text-slate-400 mt-2">
              Pas encore de réentraînement : corrigez des avis depuis le fil.
            </div>
          )}
          {etat.erreur && <div className="text-[11px] text-rose-700 mt-1">Erreur : {etat.erreur}</div>}
        </div>

        {/* Qualité sur les avis générés (vérité connue) */}
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Justesse du modèle
          </div>
          {business?.exactitude ? (
            <>
              <div className="flex gap-4 mt-1">
                <div>
                  <div className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    {pct(business.exactitude.sentiment)}
                  </div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-400">sentiment</div>
                </div>
                <div>
                  <div className="text-2xl font-extrabold text-slate-900 dark:text-white tabular-nums">
                    {pct(business.exactitude.humeur)}
                  </div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-400">humeur</div>
                </div>
              </div>
              <div className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
                sur {business.exactitude.nb} avis générés non corrigés (réponse connue)
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-600 dark:text-slate-400 mt-2">
              Mesurable sur un restaurant de démo : ses avis générés ont une réponse connue.
            </div>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 mt-4">
        <button
          type="button"
          onClick={onReentrainer}
          disabled={enCours || occupe || etat.nb_corrections === 0}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition cursor-pointer"
        >
          <Sparkles className="w-3.5 h-3.5" />
          Réentraîner maintenant
        </button>
        {business?.synthetique && (
          <button
            type="button"
            onClick={onSimuler}
            disabled={enCours || occupe}
            title="Corrige 10 erreurs du modèle avec la réponse connue des avis générés"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800 hover:bg-indigo-100 disabled:opacity-50 transition cursor-pointer"
          >
            <Wand2 className="w-3.5 h-3.5" />
            Simuler 10 corrections du gérant
          </button>
        )}
        {onReinitialiser && <button
          type="button"
          onClick={onReinitialiser}
          disabled={enCours || occupe}
          className="ml-auto flex items-center gap-1 px-2.5 py-1.5 rounded-xl text-[11px] font-semibold text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 transition cursor-pointer"
        >
          <RotateCcw className="w-3 h-3" />
          Revenir au modèle de base
        </button>}
      </div>

      {etat.historique.length > 1 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {etat.historique.map((h) => (
            <span
              key={h.numero}
              title={`${h.date} · ${h.nb_corrections} corrections${h.apprises_apres == null ? '' : ` · ${h.apprises_apres} apprises`}`}
              className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${h.accepte ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300' : 'bg-rose-50 text-rose-800 dark:bg-rose-950/50 dark:text-rose-300 line-through'}`}
            >
              fb{h.numero}
            </span>
          ))}
        </div>
      )}
    </section>
  );
};
