import React from 'react';
import { CloudFog, CloudRain, CloudSun, Minus, Sun, TrendingDown, TrendingUp } from 'lucide-react';
import { WeatherTrend } from '../types';

interface BusinessWeatherProps {
  weekId: string;
  dates: string;
  businessName: string;
  sources?: string;
  analysePar?: string;
  meteo: WeatherTrend;
  variationPts: number | null;
  nbAvis: number;
}

const METEO = {
  soleil: { icone: Sun, titre: 'Ensoleillé', texte: 'Les clients sont satisfaits.', couleur: 'text-emerald-700 dark:text-emerald-400' },
  variable: { icone: CloudSun, titre: 'Variable', texte: 'Avis partagés, quelques points à surveiller.', couleur: 'text-amber-700 dark:text-amber-400' },
  orage: { icone: CloudRain, titre: 'Orageux', texte: 'Trop d’avis négatifs : à traiter rapidement.', couleur: 'text-rose-700 dark:text-rose-400' },
  brouillard: { icone: CloudFog, titre: 'Brouillard', texte: 'Trop peu d’avis pour conclure.', couleur: 'text-slate-600 dark:text-slate-400' },
};

/** En-tête de la semaine : de qui, de quand, et quel temps il fait. */
export const BusinessWeather: React.FC<BusinessWeatherProps> = ({
  weekId,
  dates,
  businessName,
  sources = 'Google Maps et TripAdvisor',
  analysePar = 'notre modèle NLP',
  meteo,
  variationPts,
  nbAvis,
}) => {
  const temps = METEO[meteo];
  const Icone = temps.icone;
  const Fleche = !variationPts ? Minus : variationPts > 0 ? TrendingUp : TrendingDown;

  return (
    <section className="flex flex-col md:flex-row md:items-end justify-between gap-5 pt-2">
      <div className="min-w-0">
        <p className="text-sm font-semibold text-marque-700 dark:text-marque-300">
          {businessName} <span className="font-normal text-slate-500 dark:text-slate-400">· {weekId}</span>
        </p>
        <h1 className="mt-1 text-3xl sm:text-4xl font-bold text-slate-900 dark:text-white">{dates}</h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          {nbAvis} avis {sources}, {nbAvis > 1 ? 'analysés' : 'analysé'} par {analysePar}.
        </p>
      </div>

      <div className="flex items-center gap-3.5 md:max-w-sm shrink-0">
        <Icone className={`size-11 shrink-0 ${temps.couleur}`} strokeWidth={1.5} aria-hidden="true" />
        <div>
          <div className="flex flex-wrap items-baseline gap-x-2.5">
            <span className={`font-titre text-xl font-bold ${temps.couleur}`}>{temps.titre}</span>
            {variationPts !== null && (
              <span
                className="inline-flex items-center gap-1 text-sm font-semibold text-slate-700 dark:text-slate-300"
                title="Évolution de la part d'avis positifs depuis le rapport précédent"
              >
                <Fleche className="size-4" aria-hidden="true" />
                {variationPts > 0 ? '+' : ''}{variationPts.toFixed(1).replace('.', ',')} pts
              </span>
            )}
          </div>
          <p className="text-sm text-slate-600 dark:text-slate-400">{temps.texte}</p>
        </div>
      </div>
    </section>
  );
};
