import React from 'react';
import { ChevronLeft, ChevronRight, Calendar } from 'lucide-react';
import { Semaine } from '../data/donnees';

interface WeekSelectorProps {
  weeks: Semaine[];
  currentWeekId: string;
  onSelectWeek: (weekId: string) => void;
}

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
    <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-1 shadow-xs">
      <button
        type="button"
        onClick={handlePrev}
        disabled={!hasPrev}
        aria-label="Semaine précédente"
        title="Semaine précédente"
        className="w-7 h-7 flex items-center justify-center rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 disabled:opacity-30 disabled:cursor-not-allowed transition cursor-pointer"
      >
        <ChevronLeft className="w-4 h-4" />
      </button>

      <label className="flex items-center gap-2 pl-2 pr-1 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-700/50 focus-within:ring-2 focus-within:ring-emerald-500">
        <Calendar className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
        <select
          value={currentWeek.id}
          onChange={(e) => onSelectWeek(e.target.value)}
          aria-label="Choisir une semaine"
          className="max-w-[290px] py-1.5 bg-transparent text-xs font-bold text-slate-900 dark:text-white outline-none cursor-pointer"
        >
          {WEEKS_LIST.map((w) => (
            <option key={w.id} value={w.id} className="text-slate-900 bg-white dark:text-white dark:bg-slate-800">
              {w.id.slice(5)} · {w.dates} · {w.nbAvis} avis
            </option>
          ))}
        </select>
      </label>

      <button
        type="button"
        onClick={handleNext}
        disabled={!hasNext}
        aria-label="Semaine suivante"
        title="Semaine suivante"
        className="w-7 h-7 flex items-center justify-center rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 disabled:opacity-30 disabled:cursor-not-allowed transition cursor-pointer"
      >
        <ChevronRight className="w-4 h-4" />
      </button>
    </div>
  );
};
