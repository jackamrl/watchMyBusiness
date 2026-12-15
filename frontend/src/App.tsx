/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  MessageSquare,
  Bot,
  LayoutDashboard,
  BrainCircuit,
  X,
} from 'lucide-react';
import {
  CategoryId,
  WeeklyReport,
  Review,
  BusinessLeaderboardEntry,
  WeeklyTrendPoint,
} from './types';
import {
  BUSINESSES,
  CATEGORIES,
  CLOUD,
  MODELE,
  MoteurAnalyse,
  SOURCE,
  SentimentBrut,
  chargerDepuisApi,
  jeu,
  semaineParDefaut,
} from './data/donnees';
import { apiService } from './services/api';
import { boucle, EtatBoucle, session } from './services/boucle';
import { Humeur } from './types';
import { ApprentissagePanel } from './components/ApprentissagePanel';
import { AjoutRestaurantModal } from './components/AjoutRestaurantModal';
import { TopBar } from './components/TopBar';
import { BusinessWeather } from './components/BusinessWeather';
import { KpiCard } from './components/KpiCard';
import { SentimentDonut } from './components/SentimentDonut';
import { DailyVolumeChart } from './components/DailyVolumeChart';
import { WeeklyTrendChart } from './components/WeeklyTrendChart';
import { ThemeColumn } from './components/ThemeColumn';
import { ReviewFeed } from './components/ReviewFeed';
import { ComparisonTable } from './components/ComparisonTable';
import { WatchyAgentPanel } from './components/WatchyAgentPanel';
import { NotificationToast, NotificationToastData } from './components/NotificationToast';
import { AuthModal } from './components/AuthModal';
import { HumeursPanel } from './components/HumeursPanel';
import { SyntheseCard } from './components/SyntheseCard';

const fr = (x: number | null | undefined) => (x == null ? '—' : String(x).replace('.', ','));

export default function App() {
  // Navigation & selection state
  const [selectedCategory, setSelectedCategory] = useState<CategoryId>('restaurants');
  const [selectedBusinessId, setSelectedBusinessId] = useState<string>('as-du-fallafel');
  const [selectedWeekId, setSelectedWeekId] = useState<string>(semaineParDefaut('as-du-fallafel') ?? '');

  // Données vivantes (API locale) et boucle d'apprentissage
  const [dataVersion, setDataVersion] = useState(0);
  const [apiOk, setApiOk] = useState(false);
  const [moteur, setMoteur] = useState<MoteurAnalyse>('maison');
  const [etatBoucle, setEtatBoucle] = useState<EtatBoucle | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [ajoutOuvert, setAjoutOuvert] = useState(false);
  const [annonce, setAnnonce] = useState<{ texte: string; ton: 'ok' | 'info' | 'alerte' } | null>(null);
  const dernierNumero = useRef<number | null>(null);
  const dejaCharge = useRef(false);
  const [onlyToVerify, setOnlyToVerify] = useState<boolean>(false);

  // Active filters and UI state
  const [activeThemeFilter, setActiveThemeFilter] = useState<string | null>(null);
  const [highlightedClientId, setHighlightedClientId] = useState<string | null>(null);
  const [isWatchyOpen, setIsWatchyOpen] = useState<boolean>(true);
  const [activeDraftReview, setActiveDraftReview] = useState<Review | null>(null);
  const [toast, setToast] = useState<NotificationToastData | null>(null);
  const dernierAvis = jeu(selectedBusinessId)?.dernierAvis;
  const lastCollectTime = dernierAvis
    ? new Date(`${dernierAvis}T12:00:00`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' })
    : '—';
  const semaines = jeu(selectedBusinessId)?.semaines ?? [];
  const [isDarkMode, setIsDarkMode] = useState<boolean>(false);
  // Accès gérant : sans lui, on consulte seulement. `apresConnexion` : action demandée avant le code.
  const [connecte, setConnecte] = useState(!CLOUD);
  const [connexionOuverte, setConnexionOuverte] = useState(false);
  const apresConnexion = useRef<(() => void) | null>(null);
  useEffect(() => {
    session.etat().then((e) => setConnecte(e.connecte)).catch(() => setConnecte(!CLOUD));
  }, []);
  const exigerConnexion = (suite: () => void) => {
    if (connecte) return suite();
    apresConnexion.current = suite;
    setConnexionOuverte(true);
  };
  const [mobileTab, setMobileTab] = useState<'dashboard' | 'reviews' | 'watchy'>('dashboard');

  // Loaded data state
  const [report, setReport] = useState<WeeklyReport | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [leaderboard, setLeaderboard] = useState<BusinessLeaderboardEntry[]>([]);
  const [historicalTrends, setHistoricalTrends] = useState<WeeklyTrendPoint[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  // Apply dark mode class to document
  useEffect(() => {
    if (isDarkMode) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
  }, [isDarkMode]);

  const rafraichir = useCallback(async () => {
    const ok = await chargerDepuisApi(moteur);
    setApiOk(ok);
    setDataVersion((v) => v + 1);
    return ok;
  }, [moteur]);

  // Au démarrage et au changement de moteur : données de l'API (sinon le fichier embarqué)
  useEffect(() => {
    rafraichir().then((ok) => {
      // La semaine de départ venait du fichier embarqué : on prend celle des vraies données.
      if (ok && !dejaCharge.current) {
        dejaCharge.current = true;
        setSelectedWeekId((w) => semaineParDefaut('as-du-fallafel') ?? w);
      }
    });
  }, [rafraichir]);

  // Boucle : on suit l'état du modèle ; une nouvelle version → le tableau se rafraîchit
  useEffect(() => {
    if (!apiOk) return;
    let actif = true;
    const suivre = async () => {
      try {
        const e = await boucle.etat();
        if (!actif) return;
        setEtatBoucle(e);
        const numero = e.dernier?.numero ?? 0;
        if (dernierNumero.current === null) {
          dernierNumero.current = numero;
        } else if (numero !== dernierNumero.current && !e.en_cours) {
          dernierNumero.current = numero;
          if (CLOUD || e.version !== MODELE.version) await rafraichir();
          const d = e.dernier;
          if (d) {
            setAnnonce(d.accepte
              ? { ton: 'ok', texte: `Nouvelle version en service : ${d.version}. ${d.apprises_apres == null
                ? `${d.nb_corrections} corrections utilisées`
                : `${d.apprises_apres} corrections sur ${d.nb_corrections} apprises (${d.apprises_avant} avant)`} ; tous les avis ont été reclassés.` }
              : { ton: 'info', texte: 'Réentraînement terminé : la nouvelle version était moins bonne, le modèle actuel reste en service. Votre correction est conservée.' });
          }
        }
      } catch {
        /* API arrêtée : on garde les dernières données */
      }
    };
    suivre();
    const id = window.setInterval(suivre, CLOUD ? 30000 : 3000); // cloud : requêtes BigQuery
    return () => {
      actif = false;
      window.clearInterval(id);
    };
  }, [apiOk, rafraichir]);

  // Cloud : un établissement sans rapport est en cours de collecte, on guette son arrivée
  const enCollecte = CLOUD && apiOk && moteur === 'maison' && selectedBusinessId !== 'all'
    && !jeu(selectedBusinessId)?.semaines.length;
  useEffect(() => {
    if (!enCollecte) return;
    const id = window.setInterval(rafraichir, 10000);
    return () => window.clearInterval(id);
  }, [enCollecte, rafraichir]);

  // Semaine valide pour l'établissement choisi (chaque restaurant a ses semaines)
  useEffect(() => {
    if (selectedBusinessId === 'all') return;
    const liste = jeu(selectedBusinessId)?.semaines ?? [];
    if (liste.length && !liste.some((w) => w.id === selectedWeekId)) {
      setSelectedWeekId(semaineParDefaut(selectedBusinessId)!);
    }
  }, [selectedBusinessId, selectedWeekId, dataVersion]);

  // Load report and reviews
  const loadData = useCallback(async () => {
    setIsLoading(true);
    try {
      if (selectedBusinessId === 'all') {
        const lb = await apiService.getLeaderboard(selectedCategory);
        setLeaderboard(lb);
        const tous = await Promise.all(lb.map((e) =>
          apiService.getAvis(e.business.id, semaineParDefaut(e.business.id)!)));
        setReviews(tous.flatMap((r) => r.avis));
        setReport(null);
        setHistoricalTrends([]);
        return;
      }
      const j = jeu(selectedBusinessId);
      if (!j?.semaines.length) { // nouvel établissement : ne pas laisser l'ancien à l'écran
        setReport(null);
        setReviews([]);
        setHistoricalTrends([]);
        return;
      }
      if (!j.semaines.some((w) => w.id === selectedWeekId)) return;
      setReport(await apiService.getRapportDetail(selectedBusinessId, selectedWeekId));
      setReviews((await apiService.getAvis(selectedBusinessId, selectedWeekId)).avis);
      setHistoricalTrends(j.tendances);
    } catch (err) {
      console.error('Erreur chargement données:', err);
    } finally {
      setIsLoading(false);
    }
  }, [selectedWeekId, selectedBusinessId, selectedCategory, dataVersion]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const versBrut: Record<string, SentimentBrut> = {
    POSITIVE: 'POSITIF', NEGATIVE: 'NEGATIF', NEUTRAL: 'NEUTRE', MIXED: 'MIXTE',
    POSITIF: 'POSITIF', NEGATIF: 'NEGATIF', NEUTRE: 'NEUTRE', MIXTE: 'MIXTE',
  };
  const corriger = async (review: Review, sentiment: SentimentBrut, humeur: Humeur) => {
    try {
      const pred = review.prediction_modele;
      setEtatBoucle(await boucle.corriger(review.avis_id, sentiment, humeur, {
        etablissement_id: selectedBusinessId,
        texte: review.texte,
        prediction: {
          sentiment: versBrut[String(pred?.sentiment ?? review.sentiment)],
          humeur: pred?.humeur ?? review.humeur,
        },
      }));
      await rafraichir();
    } catch (err) {
      setAnnonce({ ton: 'alerte', texte: `Correction non enregistrée : ${(err as Error).message}` });
    }
  };

  const action = async (f: () => Promise<unknown>, message?: string) => {
    setOccupe(true);
    try {
      await f();
      await rafraichir();
      setEtatBoucle(await boucle.etat());
      if (message) setAnnonce({ ton: 'info', texte: message });
    } catch (err) {
      setAnnonce({ ton: 'alerte', texte: (err as Error).message });
    } finally {
      setOccupe(false);
    }
  };

  // When category changes, auto-select first business of that category unless 'all'
  const handleSelectCategory = (catId: CategoryId) => {
    setSelectedCategory(catId);
    setActiveThemeFilter(null);
    const catBusinesses = BUSINESSES.filter((b) => b.category === catId);
    if (selectedBusinessId !== 'all') {
      setSelectedBusinessId(catBusinesses[0]?.id || 'all');
    }
  };

  // Handle clicking a citation in Watchy
  const handleCitationClick = (clientId: string) => {
    setHighlightedClientId(clientId);
    setMobileTab('reviews');
    setTimeout(() => {
      const el = document.getElementById(`review-${clientId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 150);

    // Remove highlight after 4 seconds
    setTimeout(() => {
      setHighlightedClientId((current) => (current === clientId ? null : current));
    }, 4500);
  };

  // Handle click on "Répondre avec Watchy"
  const handleRespondWithWatchy = (review: Review) => {
    setActiveDraftReview(review);
    setIsWatchyOpen(true);
    setMobileTab('watchy');
  };

  const currentBusiness = BUSINESSES.find((b) => b.id === selectedBusinessId);
  const currentCategory = CATEGORIES.find((c) => c.id === selectedCategory);
  const isAllMode = selectedBusinessId === 'all';
  const businessDisplayName = isAllMode
    ? `Tous les établissements (${currentCategory?.label})`
    : currentBusiness?.name || 'Établissement';

  // Compute sparklines for the 4 KPI cards from the 8 historical trend weeks
  const sparklineAvis = historicalTrends.map((t) => t.nb_avis);
  const sparklinePositifs = historicalTrends.map((t) => t.pct_positifs);
  const sparklineNegatifs = historicalTrends.map((t) => t.pct_negatifs);
  const sparklineNeutres = historicalTrends.map((t) =>
    t.pct_positifs !== null && t.pct_negatifs !== null
      ? Math.max(0, 100 - t.pct_positifs - t.pct_negatifs)
      : null
  );

  return (
    <div
      className={`min-h-dvh flex flex-col font-sans ${
        isWatchyOpen && report ? 'lg:pr-[400px]' : '' // place du panneau Watchy, barre du haut comprise
      }`}
    >
      {/* Real-time Toast Notification */}
      <NotificationToast
        toast={toast}
        onDismiss={() => setToast(null)}
        onViewReview={handleCitationClick}
      />

      {/* Authentication Modal */}
      {connexionOuverte && (
        <AuthModal
          onClose={() => {
            apresConnexion.current = null;
            setConnexionOuverte(false);
          }}
          onConnecte={() => {
            setConnecte(true);
            setConnexionOuverte(false);
            apresConnexion.current?.();
            apresConnexion.current = null;
          }}
        />
      )}

      {/* Annonces de la boucle d'apprentissage */}
      {annonce && (
        <div
          role="status"
          className={`fixed bottom-4 left-4 z-50 max-w-md flex items-start gap-2.5 p-3.5 rounded-2xl shadow-xl border text-sm ${
            annonce.ton === 'ok'
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950 dark:bg-emerald-950 dark:border-emerald-800 dark:text-emerald-100'
              : annonce.ton === 'alerte'
              ? 'bg-rose-50 border-rose-300 text-rose-950 dark:bg-rose-950 dark:border-rose-800 dark:text-rose-100'
              : 'bg-marque-50 border-marque-300 text-marque-950 dark:bg-marque-950 dark:border-marque-800 dark:text-marque-100'
          }`}
        >
          <BrainCircuit className="w-5 h-5 shrink-0 mt-0.5" />
          <span className="flex-1">{annonce.texte}</span>
          <button type="button" onClick={() => setAnnonce(null)} aria-label="Fermer" className="cursor-pointer opacity-60 hover:opacity-100">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <AjoutRestaurantModal
        isOpen={ajoutOuvert}
        onClose={() => setAjoutOuvert(false)}
        onCree={async (id, nb, typeLibelle) => {
          await rafraichir();
          setSelectedBusinessId(id);
          setActiveThemeFilter(null);
          const derniere = semaineParDefaut(id);
          if (derniere) setSelectedWeekId(derniere);
          setAnnonce({
            ton: 'info',
            texte: nb > 0
              ? `${typeLibelle} : ${nb} avis générés et classés par notre modèle.`
              : (typeLibelle || 'Établissement créé. Collecte Apify en cours…'),
          });
        }}
      />

      {/* Top Bar */}
      <TopBar
        selectedCategory={selectedCategory}
        onSelectCategory={handleSelectCategory}
        selectedBusinessId={selectedBusinessId}
        onSelectBusiness={(id) => {
          setSelectedBusinessId(id);
          setActiveThemeFilter(null);
          const derniere = semaineParDefaut(id);
          if (derniere) setSelectedWeekId(derniere); // chaque restaurant s'ouvre sur sa dernière semaine
        }}
        selectedWeekId={selectedWeekId}
        onSelectWeek={(id) => {
          setSelectedWeekId(id);
          setActiveThemeFilter(null);
        }}
        weeks={semaines}
        onAddBusiness={apiOk ? () => exigerConnexion(() => setAjoutOuvert(true)) : undefined}
        moteur={moteur}
        onSelectMoteur={CLOUD ? setMoteur : undefined}
        lastCollectTime={lastCollectTime}
        isDarkMode={isDarkMode}
        onToggleDarkMode={() => setIsDarkMode(!isDarkMode)}
        connecte={connecte}
        onConnexion={CLOUD ? () => exigerConnexion(() => {}) : undefined}
        onDeconnexion={async () => {
          await session.fermer();
          setConnecte(false);
        }}
      />

      {/* Main Workspace Layout */}
      <div className="flex-1 flex max-w-7xl w-full mx-auto px-3 sm:px-6 py-5 gap-6">
        {/* Central Dashboard & Review Stream */}
        <main
          className="flex-1 min-w-0 space-y-6 pb-20 lg:pb-8"
        >
          {/* Mobile Tabs Switcher (< lg) */}
          <div className="flex lg:hidden bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-1 shadow-xs">
            <button
              type="button"
              onClick={() => setMobileTab('dashboard')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition cursor-pointer ${
                mobileTab === 'dashboard'
                  ? 'bg-marque-800 text-white dark:bg-marque-600'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <LayoutDashboard className="w-3.5 h-3.5" />
              <span>Tableau de bord</span>
            </button>
            <button
              type="button"
              onClick={() => setMobileTab('reviews')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition cursor-pointer ${
                mobileTab === 'reviews'
                  ? 'bg-marque-800 text-white dark:bg-marque-600'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5" />
              <span>Avis ({reviews.length})</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setMobileTab('watchy');
                setIsWatchyOpen(true);
              }}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition cursor-pointer ${
                mobileTab === 'watchy'
                  ? 'bg-marque-800 text-white dark:bg-marque-600'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <Bot className="w-3.5 h-3.5" />
              <span>Watchy IA</span>
            </button>
          </div>

          {/* Comparative Mode or Single Business Mode */}
          {isAllMode ? (
            <div className="space-y-6">
              {/* Comparative Leaderboard */}
              <ComparisonTable
                entries={leaderboard}
                categoryLabel={currentCategory?.label || 'Commerces'}
                onSelectBusiness={(bizId) => setSelectedBusinessId(bizId)}
              />

              {/* Aggregated reviews across the category */}
              <ReviewFeed
                reviews={reviews}
                activeThemeFilter={activeThemeFilter}
                onClearThemeFilter={() => setActiveThemeFilter(null)}
                highlightedClientId={highlightedClientId}
                onRespondWithWatchy={handleRespondWithWatchy}
              />
            </div>
          ) : (
            <>
              {/* Dashboard Tab Content */}
              <div
                className={`space-y-6 ${
                  mobileTab === 'reviews' || mobileTab === 'watchy' ? 'hidden lg:block' : 'block'
                }`}
              >
                {enCollecte && (
                  <div role="status" className="rounded-2xl border border-marque-200 bg-marque-50 text-marque-950 dark:border-marque-800 dark:bg-marque-950 dark:text-marque-100 p-6">
                    <div className="font-titre text-lg font-bold">Collecte et analyse en cours…</div>
                    <p className="text-sm mt-1">
                      Les avis Google de {businessDisplayName} sont récupérés puis classés par notre modèle.
                      Comptez 2 à 3 minutes. Il n’y a rien à faire : cette page se remplit toute seule.
                    </p>
                  </div>
                )}

                {!report && isLoading && !enCollecte && (
                  <div aria-busy="true" aria-label="Chargement du rapport" className="space-y-6 animate-pulse">
                    <div className="h-24 max-w-lg rounded-2xl bg-slate-200 dark:bg-slate-800" />
                    <div className="h-44 rounded-2xl bg-slate-200 dark:bg-slate-800" />
                    <div className="h-72 rounded-2xl bg-slate-200 dark:bg-slate-800" />
                  </div>
                )}

                {/* 1. Week Header & Business Weather Widget */}
                {report && (
                  <BusinessWeather
                    weekId={report.semaine_id}
                    dates={`Du ${report.debut} au ${report.fin}`}
                    businessName={businessDisplayName}
                    meteo={report.meteo}
                    variationPts={report.variation_pts}
                    nbAvis={report.nb_avis}
                    sources={currentBusiness?.synthetique ? 'avis générés pour la démo' : 'Google Maps et TripAdvisor'}
                    analysePar={moteur === 'gemini' ? 'Gemini' : `notre modèle NLP (confiance moyenne ${Math.round(report.score_confiance_moyen * 100)} %)`}
                  />
                )}

                {/* 2. 4 KPI Cards */}
                {report && (
                  <div className="grid grid-cols-2 xl:grid-cols-4 gap-px overflow-hidden rounded-2xl border border-slate-200 bg-slate-200 dark:border-slate-800 dark:bg-slate-800">
                    <KpiCard
                      title="Avis positifs"
                      value={`${fr(report.pct_positifs)} %`}
                      subtitle={`${report.repartition.POSITIVE} avis favorables`}
                      note={report.variation_pts !== null
                        ? `${report.variation_pts > 0 ? '+' : ''}${fr(report.variation_pts)} pts depuis le rapport précédent`
                        : 'Pas de semaine à comparer'}
                      sparklineData={sparklinePositifs}
                      ton="positif"
                    />
                    <KpiCard
                      title="Avis négatifs"
                      value={`${fr(report.pct_negatifs)} %`}
                      subtitle={`${report.repartition.NEGATIVE} avis défavorables`}
                      note={report.pct_negatifs > 25 ? 'Plus d’un quart des avis : à traiter' : 'Sous le seuil d’alerte de 25 %'}
                      sparklineData={sparklineNegatifs}
                      ton="negatif"
                    />
                    <KpiCard
                      title="Neutres et mitigés"
                      value={`${fr(report.pct_neutres_mitiges)} %`}
                      subtitle={`${report.repartition.MIXED} mitigés, ${report.repartition.NEUTRAL} neutres`}
                      note="Ni vraiment contents, ni vraiment déçus"
                      sparklineData={sparklineNeutres}
                      ton="mitige"
                    />
                    <KpiCard
                      title="Note moyenne"
                      value={fr(report.note_moyenne)}
                      subtitle={`sur 5, pour ${report.nb_avis} avis`}
                      note="Courbe : nombre d’avis par semaine"
                      sparklineData={sparklineAvis}
                      ton="marque"
                    />
                  </div>
                )}

                {/* Rapport du lundi + humeurs + avis à vérifier */}
                {report && (
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                    <div className="lg:col-span-7">
                      <SyntheseCard synthese={report.synthese} semaineId={report.semaine_id} />
                    </div>
                    <div className="lg:col-span-5">
                      <HumeursPanel
                        humeurs={report.humeurs}
                        nbAVerifier={report.nb_a_verifier}
                        nbAvis={report.nb_avis}
                        onShowToVerify={() => {
                          setOnlyToVerify(true);
                          setMobileTab('reviews');
                          setTimeout(() => {
                            document.getElementById('flux-avis')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                          }, 100);
                        }}
                      />
                    </div>
                  </div>
                )}

                {/* 3. Sentiment Donut & Daily Volume Chart */}
                {report && (
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                    <div className="lg:col-span-5">
                      <SentimentDonut
                        repartition={report.repartition}
                        totalAvis={report.nb_avis}
                      />
                    </div>
                    <div className="lg:col-span-7">
                      <DailyVolumeChart data={report.volume_par_jour} />
                    </div>
                  </div>
                )}

                {/* 4. Weekly Trend Evolution Chart (with strict gap handling) */}
                {!enCollecte && <WeeklyTrendChart
                  data={historicalTrends}
                  currentWeekId={selectedWeekId}
                />}

                {/* 5. Two Theme Columns: "Ce qui a posé problème" & "Ce qui a bien fonctionné" */}
                {report && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                    {/* Problems */}
                    <ThemeColumn
                      type="negative"
                      themes={report.themes_negatifs}
                      activeFilterTheme={activeThemeFilter}
                      onSelectThemeFilter={(theme) => setActiveThemeFilter(theme)}
                    />

                    {/* Successes */}
                    <ThemeColumn
                      type="positive"
                      themes={report.themes_positifs}
                      activeFilterTheme={activeThemeFilter}
                      onSelectThemeFilter={(theme) => setActiveThemeFilter(theme)}
                    />
                  </div>
                )}

                {/* Boucle d'apprentissage : corrections → réentraînement → nouvelle version */}
                {!enCollecte && <ApprentissagePanel
                  etat={etatBoucle}
                  apiDisponible={apiOk}
                  business={currentBusiness}
                  occupe={occupe}
                  onReentrainer={() => exigerConnexion(() => action(() => boucle.reentrainer(), 'Réentraînement lancé : le tableau se mettra à jour tout seul.'))}
                  onSimuler={() => action(
                    async () => {
                      const r = await boucle.simuler(selectedBusinessId, 10);
                      if (!r.corriges) throw new Error('Aucune erreur du modèle à corriger sur ce restaurant.');
                    },
                    '10 avis corrigés (réponse connue des avis générés).',
                  )}
                  onReinitialiser={CLOUD ? undefined : () => {
                    if (window.confirm('Revenir au modèle de base ? Les corrections et les versions réentraînées seront effacées.')) {
                      dernierNumero.current = null;
                      action(() => boucle.reinitialiser(), 'Modèle de base remis en service.');
                    }
                  }}
                />}
              </div>

              {/* Review Feed */}
              <div
                id="flux-avis"
                className={`scroll-mt-24 ${
                  enCollecte ? 'hidden' : mobileTab === 'dashboard' || mobileTab === 'watchy' ? 'hidden lg:block' : 'block'
                }`}
              >
                <ReviewFeed
                  reviews={reviews}
                  activeThemeFilter={activeThemeFilter}
                  onClearThemeFilter={() => setActiveThemeFilter(null)}
                  highlightedClientId={highlightedClientId}
                  onRespondWithWatchy={handleRespondWithWatchy}
                  onlyToVerify={onlyToVerify}
                  onToggleOnlyToVerify={() => setOnlyToVerify(!onlyToVerify)}
                  onCorriger={apiOk && connecte && moteur === 'maison' ? corriger : undefined}
                />
              </div>
            </>
          )}
        </main>

        {/* 3. Right Panel: The "Watchy" Agent */}
        {report && (
          <WatchyAgentPanel
            key={`${selectedBusinessId}-${report.semaine_id}-${report.nb_avis}`}
            businessId={selectedBusinessId}
            businessName={businessDisplayName}
            categoryLabel={currentCategory?.label || 'Commerce'}
            currentWeekLabel={selectedWeekId}
            report={report}
            reviews={reviews}
            isOpen={isWatchyOpen}
            onToggleOpen={() => setIsWatchyOpen(!isWatchyOpen)}
            activeDraftReview={activeDraftReview}
            onClearActiveDraftReview={() => setActiveDraftReview(null)}
            onCitationClick={handleCitationClick}
          />
        )}
      </div>

      {/* Footer */}
      <footer className="mt-auto border-t border-slate-200/80 dark:border-slate-800 bg-white/60 dark:bg-slate-900/60  py-4 text-center text-xs text-slate-600 dark:text-slate-400">
        <div className="max-w-7xl mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-slate-800 dark:text-slate-200">WatchMyBusiness</span>
            <span>• Satisfaction client, semaine après semaine</span>
          </div>
          <div className="flex items-center gap-4 text-xs text-slate-600 dark:text-slate-400">
            <span>Analyse : {moteur === 'gemini' ? 'Gemini' : `notre modèle NLP ${MODELE.version}`}</span>
            <span>•</span>
            <span>{currentBusiness?.synthetique ? 'Avis générés (démo)' : 'Collecte : Apify'}</span>
            <span>•</span>
            <span>{{ api: 'API locale, en direct', cloud: 'BigQuery, en direct', fichier: 'Données embarquées' }[SOURCE]}</span>
            <span>•</span>
            <span>Google Cloud</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
