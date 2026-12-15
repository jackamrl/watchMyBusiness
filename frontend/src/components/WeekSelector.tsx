import React from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Semaine } from '../data/donnees';

interface WeekSelectorProps {
  weeks: Semaine[];
  currentWeekId: string;
  onSelectWeek: (weekId: string) => void;
}

/** « Du 7 décembre au 13 décembre » → « 7 déc. au 13 déc. », pour tenir dans la barre. */
const abreger = (dates: string) =>
  dates
    .replace(/^Du /, '')
    .replace(/janvier|février|juillet|septembre|octobre|novembre|décembre/g, (m) =>
      ({ janvier: 'janv.', février: 'févr.', juillet: 'juil.' })[m] ?? (m === 'décembre' ? 'déc.' : `${m.slice(0, m === 'septembre' ? 4 : 3)}.`));

export const WeekSelector: React.FC<WeekSelectorProps> = ({
  weeks: WEEKS_LIST,
  currentWeekId,
  onSelectWeek,
}) => {
  const currentIndex = WEEKS_LIST.findIndex((w) => w.id === currentWeekId);
  const currentWeek = WEEKS_LIST[currentIndex] || WEEKS_LIST[0];
  if (!currentWeek) return null;

  const hasNext = currentIndex > 0; // closer to current (W42 is index 0)
  const hasPrev = currentIndex < WEEKS_LIST.length - 1; // older

  const handlePrev = () => {
    if (hasPrev) {
      onSelectWeek(WEEKS_LIST[currentIndex + 1].id);
    }
  };

  const handleNext = () => {
    if (hasNext) {
      onSelectWeek(WEEKS_LIST[currentIndex - 1].id);
    }
  };

  return (
    <div className="flex items-center bg-white/10 rounded-xl p-1 min-w-0 max-w-full">
      <button type="button" onClick={handlePrev} disabled={!hasPrev} aria-label="Semaine précédente" title="Semaine précédente" className="size-8 flex items-center justify-center rounded-lg text-white hover:bg-white/10 disabled:opacity-30 disabled:cursor-not-allowed transition-colors cursor-pointer">
        <ChevronLeft className="size-4" />
      </button>
      <select
        value={currentWeek.id}
        onChange={(e) => onSelectWeek(e.target.value)}
        aria-label="Choisir une semaine"
        className="h-8 min-w-0 flex-1 sm:max-w-[285px] px-1.5 truncate rounded-lg bg-transparent text-sm font-semibold text-white hover:bg-white/10 cursor-pointer"
      >
        {WEEKS_LIST.map((w) => (
          <option key={w.id} value={w.id} className="text-slate-900 bg-white">
            {w.id} · {abreger(w.dates)} · {w.nbAvis} avis
          </option>
        ))}
      </select>
      <button type="button" onClick={handleNext} disabled={!hasNext} aria-label="Semaine suivante" title="Semaine suivante" className="size-8 flex items-center justify-center rounded-lg text-white hover:bg-white/10 disabled:opacity-30 disabled:cursor-not-allowed transition-colors cursor-pointer">
        <ChevronRight className="size-4" />
      </button>
    </div>
  );
};
