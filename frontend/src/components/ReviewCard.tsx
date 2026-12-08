import React, { useState } from 'react';
import { Star, MessageSquarePlus, Sparkles, UserCheck, PencilLine, Check, Loader2 } from 'lucide-react';
import { Humeur, Review, SentimentType } from '../types';
import { HUMEURS, ORDRE_HUMEURS } from '../utils/humeurs';
import { SentimentBrut } from '../data/donnees';

interface ReviewCardProps {
  review: Review;
  isHighlighted?: boolean;
  highlightSearchTerm?: string;
  onRespondWithWatchy: (review: Review) => void;
  /** Correction du gérant, envoyée à la boucle d'apprentissage (absente en mode fichier). */
  onCorriger?: (review: Review, sentiment: SentimentBrut, humeur: Humeur) => Promise<void>;
}

const VERS_BRUT: Record<SentimentType, SentimentBrut> = {
  POSITIVE: 'POSITIF', NEGATIVE: 'NEGATIF', NEUTRAL: 'NEUTRE', MIXED: 'MIXTE',
};
const LIBELLES_SENTIMENT: Record<SentimentBrut, string> = {
  POSITIF: 'Positif', NEGATIF: 'Négatif', NEUTRE: 'Neutre', MIXTE: 'Mitigé',
};

export const ReviewCard: React.FC<ReviewCardProps> = ({
  review,
  isHighlighted,
  highlightSearchTerm,
  onRespondWithWatchy,
  onCorriger,
}) => {
  const [enCorrection, setEnCorrection] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [sentimentCorrige, setSentimentCorrige] = useState<SentimentBrut>(VERS_BRUT[review.sentiment]);
  const [humeurCorrigee, setHumeurCorrigee] = useState<Humeur>(review.humeur ?? 'neutre');

  const enregistrer = async () => {
    if (!onCorriger) return;
    setEnvoi(true);
    try {
      await onCorriger(review, sentimentCorrige, humeurCorrigee);
      setEnCorrection(false);
    } finally {
      setEnvoi(false);
    }
  };

  const sentimentStyles = {
    POSITIVE: {
      badge: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border-emerald-300 dark:border-emerald-800',
      label: 'POSITIF',
      indicator: 'bg-emerald-500',
    },
    NEGATIVE: {
      badge: 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300 border-rose-300 dark:border-rose-800',
      label: 'NÉGATIF',
      indicator: 'bg-rose-500',
    },
    NEUTRAL: {
      badge: 'bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-300 border-slate-300 dark:border-slate-700',
      label: 'NEUTRE',
      indicator: 'bg-slate-500',
    },
    MIXED: {
      badge: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border-amber-300 dark:border-amber-800',
      label: 'MITIGÉ',
      indicator: 'bg-amber-500',
    },
  }[review.sentiment];

  const formattedDate = new Date(review.date).toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });

  const isNegativeOrMixed = review.sentiment === 'NEGATIVE' || review.sentiment === 'MIXED';

  // Highlight search term helper
  const renderHighlightedText = (text: string, query?: string) => {
    if (!query || !query.trim()) return text;
    const terms = query.trim().split(/\s+/).filter(Boolean);
    if (terms.length === 0) return text;
    const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    try {
      const regex = new RegExp(`(${escaped})`, 'gi');
      const parts = text.split(regex);
      return parts.map((part, i) =>
        regex.test(part) ? (
          <mark
            key={i}
            className="bg-amber-200 text-amber-950 dark:bg-amber-500/30 dark:text-amber-200 px-1 py-0.5 rounded font-semibold"
          >
            {part}
          </mark>
        ) : (
          part
        )
      );
    } catch {
      return text;
    }
  };

  return (
    <article
      id={`review-${review.client_id}`}
      className={`relative p-4 rounded-2xl bg-white dark:bg-slate-900 border transition-all duration-300 ${
        isHighlighted
          ? 'ring-2 ring-emerald-500 border-emerald-400 dark:border-emerald-600 shadow-lg bg-emerald-50/20'
          : 'border-slate-200/80 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 shadow-xs'
      } ${review.isNew ? 'animate-in slide-in-from-top-4 duration-500' : ''}`}
    >
      {/* Header: Rating, Client ID, Date, Sentiment Badge */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          {/* Anonymized Client ID */}
          <div className="flex items-center gap-1.5 px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-mono text-xs font-bold">
            <UserCheck className="w-3 h-3 text-slate-400" />
            <span>{review.client_id}</span>
          </div>

          {/* Google Stars Rating */}
          <div className="flex items-center" aria-label={`Note Google : ${review.note_google} sur 5`}>
            {[1, 2, 3, 4, 5].map((star) => (
              <Star
                key={star}
                className={`w-3.5 h-3.5 ${
                  star <= review.note_google
                    ? 'text-amber-400 fill-amber-400'
                    : 'text-slate-200 dark:text-slate-700'
                }`}
              />
            ))}
          </div>

          <span className="text-slate-300 dark:text-slate-700">•</span>
          <time className="text-xs text-slate-600 dark:text-slate-400">{formattedDate}</time>
          {review.source && (
            <span className="text-[10px] font-semibold text-slate-500 dark:text-slate-400">{review.source}</span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {review.corrige && (
            <span
              title={review.prediction_modele
                ? `Le modèle avait prédit : ${review.prediction_modele.sentiment} · ${review.prediction_modele.humeur ?? '—'}`
                : 'Corrigé par le gérant'}
              className="flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300"
            >
              <Check className="w-3 h-3" />
              Corrigé
            </span>
          )}

          {review.a_verifier && (
            <span
              title="Confiance du modèle sous son seuil : à relire"
              className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300"
            >
              À vérifier
            </span>
          )}

          {/* New Badge */}
          {review.isNew && (
            <span className="flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-500 text-white animate-pulse">
              <Sparkles className="w-3 h-3" />
              Nouveau
            </span>
          )}

          {/* Sentiment Badge with Confidence Score */}
          <span
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border flex items-center gap-1.5 ${sentimentStyles.badge}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${sentimentStyles.indicator}`} />
            {sentimentStyles.label}{review.corrige ? '' : ` · ${Math.round(review.score * 100)}%`}
          </span>
        </div>
      </div>

      {/* Review Text with Search Highlight */}
      <p className="text-xs sm:text-sm text-slate-800 dark:text-slate-200 mt-2.5 leading-relaxed font-normal">
        {renderHighlightedText(review.texte, highlightSearchTerm)}
      </p>

      {/* Footer: Clean Business Theme Tags + Action */}
      <div className="flex flex-wrap items-center justify-between gap-2 mt-3 pt-2.5 border-t border-slate-100 dark:border-slate-800/80">
        {/* Business themes only (no stop words) */}
        <div className="flex flex-wrap items-center gap-1.5">
          {review.humeur && HUMEURS[review.humeur] && (
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 mr-1">
              {HUMEURS[review.humeur].emoji} {HUMEURS[review.humeur].libelle}
            </span>
          )}
          {review.themes.length > 0 && (
            <span className="text-[10px] uppercase font-bold text-slate-400 dark:text-slate-500 mr-1">
              Thèmes :
            </span>
          )}
          {review.themes.map((theme) => {
            const polarite = review.themes_detail?.find((t) => t.libelle === theme)?.polarite;
            const isThemeMatched =
              highlightSearchTerm &&
              theme.toLowerCase().includes(highlightSearchTerm.trim().toLowerCase());
            return (
              <span
                key={theme}
                className={`text-[11px] font-semibold px-2 py-0.5 rounded-md border transition-all ${
                  isThemeMatched
                    ? 'bg-amber-100 dark:bg-amber-950/80 text-amber-900 dark:text-amber-200 border-amber-300 dark:border-amber-700 font-bold'
                    : polarite === 'negatif'
                    ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-800 dark:text-rose-300 border-rose-200/70 dark:border-rose-800/60'
                    : polarite === 'positif'
                    ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300 border-emerald-200/70 dark:border-emerald-800/60'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200/60 dark:border-slate-700/60'
                }`}
                title={polarite ? `Thème ${polarite}` : undefined}
              >
                {polarite === 'negatif' ? '− ' : polarite === 'positif' ? '+ ' : ''}{theme}
              </span>
            );
          })}
        </div>

        <div className="flex items-center gap-2 ml-auto">
        {onCorriger && !enCorrection && (
          <button
            type="button"
            onClick={() => setEnCorrection(true)}
            title="Le modèle s'est trompé ? Corrigez-le : il réapprendra."
            className="flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 transition cursor-pointer"
          >
            <PencilLine className="w-3.5 h-3.5" />
            {review.corrige ? 'Modifier' : 'Corriger'}
          </button>
        )}
        {/* Action Button: Répondre avec Watchy (recommended for negative/mixed reviews) */}
        {isNegativeOrMixed && (
          <button
            type="button"
            onClick={() => onRespondWithWatchy(review)}
            className="flex items-center gap-1.5 px-3 py-1 rounded-xl text-xs font-bold text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/60 hover:bg-indigo-100 dark:hover:bg-indigo-900/80 border border-indigo-200/80 dark:border-indigo-800/80 transition cursor-pointer shadow-xs ml-auto"
          >
            <MessageSquarePlus className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Répondre avec Watchy</span>
          </button>
        )}
        </div>
      </div>

      {enCorrection && (
        <div className="mt-3 p-3 rounded-xl bg-indigo-50/70 dark:bg-indigo-950/40 border border-indigo-200/70 dark:border-indigo-800/60 space-y-2">
          <div className="text-[11px] font-bold text-indigo-900 dark:text-indigo-200">
            Votre lecture de l'avis (le modèle réapprendra à partir de vos corrections)
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(LIBELLES_SENTIMENT) as SentimentBrut[]).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSentimentCorrige(s)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold border cursor-pointer ${
                  sentimentCorrige === s
                    ? 'bg-indigo-600 text-white border-indigo-600'
                    : 'bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                }`}
              >
                {LIBELLES_SENTIMENT[s]}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {ORDRE_HUMEURS.map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHumeurCorrigee(h)}
                className={`px-2 py-1 rounded-lg text-xs font-semibold border cursor-pointer ${
                  humeurCorrigee === h
                    ? 'bg-indigo-600 text-white border-indigo-600'
                    : 'bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                }`}
              >
                {HUMEURS[h].emoji} {HUMEURS[h].libelle}
              </button>
            ))}
          </div>
          <div className="flex gap-2 pt-1">
            <button
              type="button"
              onClick={enregistrer}
              disabled={envoi}
              className="flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 cursor-pointer"
            >
              {envoi ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
              Enregistrer la correction
            </button>
            <button
              type="button"
              onClick={() => setEnCorrection(false)}
              className="px-3 py-1 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-400 hover:bg-white/60 cursor-pointer"
            >
              Annuler
            </button>
          </div>
        </div>
      )}
    </article>
  );
};
