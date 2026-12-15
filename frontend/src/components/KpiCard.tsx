import React from 'react';

interface KpiCardProps {
  title: string;
  value: string | number;
  subtitle: string;
  note: string;
  sparklineData: (number | null)[];
  /** Couleur de sens : seule la courbe et le repère la portent. */
  ton: 'marque' | 'positif' | 'negatif' | 'mitige';
}

const COULEURS = {
  marque: 'text-marque-600 dark:text-marque-400',
  positif: 'text-emerald-600 dark:text-emerald-400',
  negatif: 'text-rose-600 dark:text-rose-400',
  mitige: 'text-amber-600 dark:text-amber-400',
};

const LARGEUR = 100;
const HAUTEUR = 28;

/** Tracé SVG ; une semaine sans donnée coupe la ligne au lieu de la faire chuter à zéro. */
function trace(valeurs: (number | null)[]): string {
  const connues = valeurs.filter((v): v is number => v !== null);
  if (connues.length < 2) return '';
  const min = Math.min(...connues);
  const etendue = Math.max(...connues) - min || 1;
  let dessine = false;
  return valeurs
    .map((v, i) => {
      if (v === null) {
        dessine = false;
        return '';
      }
      const x = 2 + (i / (valeurs.length - 1)) * (LARGEUR - 4);
      const y = HAUTEUR - 2 - ((v - min) / etendue) * (HAUTEUR - 4);
      const point = `${dessine ? 'L' : 'M'} ${x.toFixed(1)},${y.toFixed(1)}`;
      dessine = true;
      return point;
    })
    .join(' ');
}

/** Une case de la bande d'indicateurs (voir App : grille à filets, pas de cartes séparées). */
export const KpiCard: React.FC<KpiCardProps> = ({ title, value, subtitle, note, sparklineData, ton }) => (
  <div className="bg-white dark:bg-slate-900 p-4 sm:p-5 min-w-0">
    <div className="flex items-center gap-2 text-sm font-medium text-slate-600 dark:text-slate-400">
      <span className={`size-2 rounded-full bg-current ${COULEURS[ton]}`} aria-hidden="true" />
      {title}
    </div>
    <div className="mt-2 font-titre text-4xl font-bold text-slate-900 dark:text-white">{value}</div>
    <div className="mt-1 text-sm text-slate-600 dark:text-slate-400">{subtitle}</div>
    <svg
      viewBox={`0 0 ${LARGEUR} ${HAUTEUR}`}
      preserveAspectRatio="none"
      className={`mt-3 h-7 w-full ${COULEURS[ton]}`}
      role="img"
      aria-label={`${title} : évolution sur 12 semaines`}
    >
      <path d={trace(sparklineData)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
    <div className="mt-2 text-xs text-slate-500 dark:text-slate-400">{note}</div>
  </div>
);
