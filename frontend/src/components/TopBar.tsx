import React from 'react';
import { Sun, Moon, LogIn, LogOut } from 'lucide-react';
import { WatchyEyeLogo } from './WatchyEyeLogo';
import { CategorySelector } from './CategorySelector';
import { BusinessSelector } from './BusinessSelector';
import { WeekSelector } from './WeekSelector';
import { CategoryId } from '../types';
import { CATEGORIES, MoteurAnalyse, Semaine } from '../data/donnees';

interface TopBarProps {
  selectedCategory: CategoryId;
  onSelectCategory: (id: CategoryId) => void;
  selectedBusinessId: string;
  onSelectBusiness: (id: string) => void;
  selectedWeekId: string;
  onSelectWeek: (id: string) => void;
  weeks: Semaine[];
  onAddBusiness?: () => void;
  lastCollectTime: string;
  isDarkMode: boolean;
  onToggleDarkMode: () => void;
  connecte: boolean;
  onConnexion?: () => void; // absent en démo locale : pas de code d'accès
  onDeconnexion: () => void;
  moteur?: MoteurAnalyse;
  onSelectMoteur?: (moteur: MoteurAnalyse) => void; // cloud : Notre modèle / Gemini
}

export const TopBar: React.FC<TopBarProps> = ({
  selectedCategory,
  onSelectCategory,
  selectedBusinessId,
  onSelectBusiness,
  selectedWeekId,
  onSelectWeek,
  weeks,
  onAddBusiness,
  lastCollectTime,
  isDarkMode,
  onToggleDarkMode,
  connecte,
  onConnexion,
  onDeconnexion,
  moteur,
  onSelectMoteur,
}) => {
  return (
    <header className="sticky top-0 z-40 bg-marque-900 text-white">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <WatchyEyeLogo size="sm" surSombre />

          {CATEGORIES.length > 1 && (
            <CategorySelector selectedCategory={selectedCategory} onSelectCategory={onSelectCategory} />
          )}

          <div className="flex items-center gap-1 sm:gap-2 shrink-0">
            <span className="hidden sm:inline text-sm text-marque-200 mr-2" title="Date du dernier avis collecté">
              Dernier avis : {lastCollectTime}
            </span>
            <button
              type="button"
              onClick={onToggleDarkMode}
              aria-label={isDarkMode ? 'Passer en mode clair' : 'Passer en mode sombre'}
              title={isDarkMode ? 'Passer en mode clair' : 'Passer en mode sombre'}
              className="size-9 rounded-xl text-marque-100 hover:bg-white/10 flex items-center justify-center transition-colors cursor-pointer"
            >
              {isDarkMode ? <Sun className="size-4.5" /> : <Moon className="size-4.5" />}
            </button>
            {onConnexion && (
              <button
                type="button"
                onClick={connecte ? onDeconnexion : onConnexion}
                aria-label={connecte ? 'Se déconnecter' : 'Se connecter'}
                className="h-9 px-3 rounded-xl text-sm font-semibold text-white bg-white/10 hover:bg-white/15 flex items-center gap-2 transition-colors cursor-pointer"
              >
                {connecte ? <LogOut className="size-4" /> : <LogIn className="size-4" />}
                <span className="hidden sm:inline">{connecte ? 'Se déconnecter' : 'Se connecter'}</span>
              </button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <BusinessSelector
            currentCategoryId={selectedCategory}
            selectedBusinessId={selectedBusinessId}
            onSelectBusiness={onSelectBusiness}
            onAddBusiness={onAddBusiness}
          />

          <div className="flex flex-wrap items-center gap-2.5 min-w-0">
            {onSelectMoteur && (
              <div className="flex items-center bg-white/10 rounded-xl p-1" role="group" aria-label="Moteur d'analyse">
                {([
                  ['maison', 'Notre modèle', 'Analyses de notre modèle NLP, entraîné de zéro'],
                  ['gemini', 'Gemini', 'Analyses de Gemini, pour comparer'],
                ] as const).map(([id, libelle, aide]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onSelectMoteur(id)}
                    aria-pressed={moteur === id}
                    title={aide}
                    className={`h-8 px-3 text-sm font-semibold rounded-lg transition-colors cursor-pointer ${
                      moteur === id ? 'bg-white text-marque-900' : 'text-marque-100 hover:bg-white/10'
                    }`}
                  >
                    {libelle}
                  </button>
                ))}
              </div>
            )}
            <WeekSelector weeks={weeks} currentWeekId={selectedWeekId} onSelectWeek={onSelectWeek} />
          </div>
        </div>
      </div>
    </header>
  );
};
