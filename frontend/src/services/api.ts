import {
  WeeklyReport,
  Review,
  DailyVolume,
  BusinessLeaderboardEntry,
  ThemeMetric,
} from '../types';
import { politesse } from '../utils/politesse';
import { BUSINESSES, completerSemaine, jeu, RapportBrut, semaineParDefaut, SOURCE } from '../data/donnees';
import { boucle } from './boucle';
import { calculateAverageConfidence, determineBusinessWeather } from '../utils/metrics';

/* Toutes les réponses sont calculées à partir des avis classés par notre modèle NLP
 * (API locale ou src/data/donnees-modele.json) : aucun chiffre n'est inventé. */

const donneesDe = (etab: string) => {
  const j = jeu(etab);
  if (!j) throw new Error(`établissement inconnu : ${etab}`);
  return j;
};

export interface RapportsSummaryItem {
  semaine_id: string;
  debut: string;
  fin: string;
  nb_avis: number;
  pct_positifs: number;
  pct_negatifs: number;
  tendance: 'positive' | 'negative' | 'mitigee' | 'indeterminee';
}

export interface GetRapportsResponse {
  nb: number;
  rapports: RapportsSummaryItem[];
}

export interface GetAvisResponse {
  nb: number;
  avis: Review[];
}

const rapportPrecedent = (rapports: RapportBrut[], semaine_id: string): RapportBrut | undefined => {
  const i = rapports.findIndex((r) => r.semaine_id === semaine_id);
  return i >= 0 ? rapports[i + 1] : undefined; // le plus récent d'abord
};

const variation = (r: RapportBrut, precedent?: RapportBrut): number | null =>
  precedent && precedent.nb_avis ? Math.round((r.pct_positif - precedent.pct_positif) * 10) / 10 : null;

function themesClasses(
  r: RapportBrut,
  cle: 'top_negatifs' | 'top_positifs',
  precedent?: RapportBrut,
): ThemeMetric[] {
  return r[cle].map((t) => {
    const avant = precedent?.[cle].find((p) => p.theme === t.theme);
    const ecart = precedent ? Math.round((t.part - (avant?.part ?? 0)) * 10) / 10 : undefined;
    return {
      theme: t.libelle,
      libelle: t.libelle,
      occurrences: t.occurrences,
      pourcentage: t.part,
      variation_pts: ecart,
      tendance: ecart === undefined ? undefined : ecart > 0.5 ? 'hausse' : ecart < -0.5 ? 'baisse' : 'stable',
      citations: t.exemples.map((e) => e.extrait.replace(/<br\s*\/?>/gi, ' ')),
    };
  });
}

export const apiService = {
  async getRapports(etab: string): Promise<GetRapportsResponse> {
    const { rapports: liste, semaines } = donneesDe(etab);
    const rapports = liste.map((r) => {
      const meteo = determineBusinessWeather(
        r.pct_positif, r.pct_negatif, variation(r, rapportPrecedent(liste, r.semaine_id)), r.nb_avis,
      );
      const semaine = semaines.find((w) => w.id === r.semaine_id)!;
      const [debut, fin] = semaine.dates.replace('Du ', '').split(' au ');
      return {
        semaine_id: r.semaine_id, debut, fin, nb_avis: r.nb_avis,
        pct_positifs: r.pct_positif, pct_negatifs: r.pct_negatif, tendance: meteo.tendance,
      };
    });
    return { nb: rapports.length, rapports };
  },

  async getRapportDetail(etab: string, semaine_id: string): Promise<WeeklyReport> {
    // La semaine précédente aussi : ses thèmes servent à calculer les variations ;
    // et la plus récente, pour la date du « dernier avis ».
    const avant = rapportPrecedent(donneesDe(etab).rapports, semaine_id);
    await Promise.all([semaine_id, avant?.semaine_id, donneesDe(etab).semaines[0]?.id].map((id) => id && completerSemaine(etab, id)));
    const { rapports, semaines, avis: tous } = donneesDe(etab);
    const r = rapports.find((x) => x.semaine_id === semaine_id) || rapports[0];
    const precedent = rapportPrecedent(rapports, r.semaine_id);
    const semaine = semaines.find((w) => w.id === r.semaine_id)!;
    const [debut, fin] = semaine.dates.replace('Du ', '').split(' au ');
    const avis = tous.filter((a) => a.semaine_id === r.semaine_id);
    const variationPts = variation(r, precedent);
    const meteo = determineBusinessWeather(r.pct_positif, r.pct_negatif, variationPts, r.nb_avis);

    const volume_par_jour: DailyVolume[] = Array.from({ length: 7 }, (_, k) => {
      const jour = new Date(`${r.periode_debut}T12:00:00`);
      jour.setDate(jour.getDate() + k);
      const iso = jour.toISOString().slice(0, 10);
      const duJour = avis.filter((a) => a.date.startsWith(iso));
      const nom = jour.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric' });
      return {
        date: iso,
        jourNom: nom.charAt(0).toUpperCase() + nom.slice(1).replace('.', ''),
        nb: duJour.length,
        positifs: duJour.filter((a) => a.sentiment === 'POSITIVE').length,
        negatifs: duJour.filter((a) => a.sentiment === 'NEGATIVE').length,
        neutres: duJour.filter((a) => a.sentiment === 'NEUTRAL').length,
        mitiges: duJour.filter((a) => a.sentiment === 'MIXED').length,
      };
    });

    return {
      semaine_id: r.semaine_id,
      debut,
      fin,
      nb_avis: r.nb_avis,
      repartition: {
        POSITIVE: r.nb_positif, NEGATIVE: r.nb_negatif, NEUTRAL: r.nb_neutre, MIXED: r.nb_mixte,
      },
      pct_positifs: r.pct_positif,
      pct_negatifs: r.pct_negatif,
      pct_neutres_mitiges: Math.round((r.pct_neutre + r.pct_mixte) * 10) / 10,
      score_confiance_moyen: calculateAverageConfidence(avis),
      tendance: meteo.tendance,
      variation_pts: variationPts,
      meteo: meteo.meteo,
      meteo_libelle: meteo.meteoLibelle,
      volume_par_jour,
      themes_negatifs: themesClasses(r, 'top_negatifs', precedent),
      themes_positifs: themesClasses(r, 'top_positifs', precedent),
      humeurs: r.humeurs,
      nb_a_verifier: r.nb_a_verifier,
      note_moyenne: r.note_moyenne,
      synthese: r.synthese,
    };
  },

  async getAvis(etab: string, semaine_id: string): Promise<GetAvisResponse> {
    await completerSemaine(etab, semaine_id);
    const avis = donneesDe(etab).avis.filter((a) => a.semaine_id === semaine_id);
    return { nb: avis.length, avis };
  },

  /** Classement par part d'avis positifs, chacun sur sa dernière semaine complète. */
  async getLeaderboard(categoryId: string): Promise<BusinessLeaderboardEntry[]> {
    const liste = BUSINESSES.filter((b) => b.category === categoryId && jeu(b.id)?.rapports.length);
    const entrees = await Promise.all(liste.map(async (business) => {
      const report = await apiService.getRapportDetail(business.id, semaineParDefaut(business.id)!);
      return {
        business,
        nb_avis: report.nb_avis,
        pct_positifs: report.pct_positifs,
        pct_negatifs: report.pct_negatifs,
        tendance: report.tendance,
        variation_pts: report.variation_pts,
        top_probleme: report.themes_negatifs[0]?.libelle || 'Aucun problème majeur',
        top_force: report.themes_positifs[0]?.libelle || 'Satisfaction globale',
        score_confiance: report.score_confiance_moyen,
      };
    }));
    return entrees.sort((a, b) => b.pct_positifs - a.pct_positifs || b.nb_avis - a.nb_avis);
  },

  /** Assistant Watchy. Avec l'API : NOTRE modèle comprend la question, la réponse vient
   * des faits de la semaine, Gemini prend le relais si le modèle n'est pas sûr.
   * Sans l'API : agent à règles local. */
  async chatWithWatchy(
    prompt: string,
    context: {
      businessId: string; businessName: string; category: string; weekLabel: string;
      report: WeeklyReport; reviews: Review[];
    },
  ): Promise<{
    text: string; citations: string[]; recommendedActions?: string[];
    moteur: 'maison' | 'gemini' | 'repli' | 'regles';
    comprehension?: { intention: string; theme?: string; confiance: number };
  }> {
    if (SOURCE === 'api' || SOURCE === 'cloud') {
      try {
        const r = await boucle.watchy(context.businessId, context.report.semaine_id, prompt);
        // [[review_id]] → [AV-0042], l'identifiant affiché dans le fil d'avis
        const ids = new Map((jeu(context.businessId)?.avis ?? []).map((a) => [a.avis_id, a.client_id]));
        const text = r.texte.replace(/\[\[([^\]]+)\]\]/g, (_, id: string) => {
          const c = ids.get(id);
          return c ? `[${c}]` : '';
        });
        return {
          text,
          citations: r.citations.map((id) => ids.get(id)).filter((c): c is string => !!c),
          recommendedActions: r.actions.length ? r.actions : undefined,
          moteur: r.moteur,
          comprehension: r.comprehension,
        };
      } catch {
        /* API indisponible : on bascule sur les règles locales */
      }
    }
    return { ...repondre(prompt, context), moteur: 'regles' };
  },

  async draftReply(
    review: Review,
    tone: 'professionnel' | 'chaleureux' | 'commercial',
    businessName: string,
  ): Promise<string> {
    return brouillonReponse(review, tone, businessName);
  },
};

/* ---------------------------------------------------------------------- */
/* Assistant Watchy : agent à règles, sans modèle externe                  */
/* ---------------------------------------------------------------------- */

const fr = (x: number | null | undefined) => (x == null ? '—' : String(x).replace('.', ','));

const ACTIONS: Record<string, string> = {
  Attente: "Renforcer le service aux heures de pointe et afficher le temps d'attente estimé dans la file.",
  'Service et accueil': "Faire un point d'équipe sur l'accueil : sourire, explication du fonctionnement de la file.",
  Prix: 'Rendre les prix plus visibles avant la commande et valoriser les portions.',
  'Qualité de la cuisine': 'Vérifier la régularité des recettes et la fraîcheur des ingrédients sur les créneaux chargés.',
  'Cadre et ambiance': 'Améliorer le confort de la salle (bruit, places assises) aux heures de pointe.',
  Hygiène: "Renforcer la fréquence de nettoyage des tables et de la salle pendant le service.",
  Régularité: 'Standardiser les portions et la préparation entre les équipes.',
  'Vente à emporter': "Vérifier l'emballage et la rapidité de la vente à emporter.",
};

function avisSur(reviews: Review[], libelle: string, polarite: 'negatif' | 'positif'): Review[] {
  return reviews.filter((r) => r.themes_detail?.some((t) => t.libelle === libelle && t.polarite === polarite));
}

function repondre(
  prompt: string,
  ctx: { businessName: string; weekLabel: string; report: WeeklyReport; reviews: Review[] },
): { text: string; citations: string[]; recommendedActions?: string[] } {
  const q = prompt.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
  const r = ctx.report;
  const neg = r.themes_negatifs[0];
  const pos = r.themes_positifs[0];
  const citations: string[] = [];
  const citer = (liste: Review[]) => {
    const a = liste[0];
    if (a) citations.push(a.client_id);
    return a ? ` (voir [${a.client_id}])` : '';
  };
  const variation = r.variation_pts == null
    ? "pas de semaine précédente pour comparer"
    : `${r.variation_pts > 0 ? '+' : ''}${fr(r.variation_pts)} pts d'avis positifs par rapport à la semaine précédente`;

  const poli = politesse(prompt, ctx.businessName, ctx.weekLabel);
  if (poli) return { text: poli, citations };

  if (r.nb_avis === 0) {
    return { text: `Aucun avis n'a été collecté sur la ${ctx.weekLabel}.`, citations };
  }

  // Thème précis demandé (« attente », « prix »…)
  const themeDemande = [...r.themes_negatifs, ...r.themes_positifs]
    .map((t) => t.libelle)
    .find((l) => q.includes(l.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').split(' ')[0]));
  if (themeDemande && !q.includes('resume')) {
    const n = avisSur(ctx.reviews, themeDemande, 'negatif');
    const p = avisSur(ctx.reviews, themeDemande, 'positif');
    return {
      text: `Sur la ${ctx.weekLabel}, le thème **« ${themeDemande} »** apparaît dans **${n.length} avis négatifs**` +
        `${citer(n)} et **${p.length} avis positifs**${citer(p)}.` +
        (n.length > p.length ? "\n\nC'est un point d'effort cette semaine." : "\n\nC'est plutôt un point fort cette semaine."),
      citations,
      recommendedActions: n.length && ACTIONS[themeDemande] ? [ACTIONS[themeDemande]] : undefined,
    };
  }

  if (q.includes('pourquoi') || q.includes('negati') || q.includes('probleme') || q.includes('priorit')) {
    if (!neg) {
      return { text: `Aucun thème négatif récurrent sur la ${ctx.weekLabel} : ${fr(r.pct_negatifs)} % d'avis négatifs seulement.`, citations };
    }
    const n = avisSur(ctx.reviews, neg.libelle, 'negatif');
    return {
      text: `Le problème n°1 de la ${ctx.weekLabel} est **« ${neg.libelle} »** : ${neg.occurrences} avis négatifs, ` +
        `soit ${fr(neg.pourcentage)} % des critiques classées par thème${citer(n)}.` +
        (neg.citations[0] ? `\n\nUn client écrit : « ${neg.citations[0]} »` : '') +
        (r.themes_negatifs[1] ? `\n\nViennent ensuite « ${r.themes_negatifs[1].libelle} » (${r.themes_negatifs[1].occurrences} avis).` : ''),
      citations,
      recommendedActions: r.themes_negatifs.slice(0, 2).map((t) => ACTIONS[t.libelle]).filter(Boolean),
    };
  }

  if (q.includes('compar') || q.includes('precedente') || q.includes('evolu')) {
    return {
      text: `Sur la ${ctx.weekLabel} : **${fr(r.pct_positifs)} %** d'avis positifs, ${variation}.` +
        `\n\nVolume : ${r.nb_avis} avis, note moyenne ${fr(r.note_moyenne)} / 5.`,
      citations,
    };
  }

  if (q.includes('verifier') || q.includes('doute') || q.includes('confiance') || q.includes('hesit')) {
    const doutes = ctx.reviews.filter((a) => a.a_verifier);
    return {
      text: `Notre modèle hésite sur **${doutes.length} avis** cette semaine${citer(doutes)} : sa confiance est sous ` +
        `son seuil. Ils sont marqués « à vérifier » dans le fil d'avis, à relire avant d'agir.`,
      citations,
    };
  }

  // Par défaut : résumé de la semaine
  return {
    text: `Sur la ${ctx.weekLabel}, **${ctx.businessName}** reçoit **${r.nb_avis} avis** (note moyenne ${fr(r.note_moyenne)} / 5) : ` +
      `**${fr(r.pct_positifs)} % positifs**, ${fr(r.pct_negatifs)} % négatifs, ${variation}.` +
      (pos ? `\n\nPoint fort : **« ${pos.libelle} »** (${pos.occurrences} avis positifs${citer(avisSur(ctx.reviews, pos.libelle, 'positif'))}).` : '') +
      (neg ? `\n\nPoint d'effort : **« ${neg.libelle} »** (${neg.occurrences} avis négatifs${citer(avisSur(ctx.reviews, neg.libelle, 'negatif'))}).` : ''),
    citations,
    recommendedActions: neg && ACTIONS[neg.libelle] ? [ACTIONS[neg.libelle]] : undefined,
  };
}

function brouillonReponse(
  review: Review,
  tone: 'professionnel' | 'chaleureux' | 'commercial',
  businessName: string,
): string {
  const theme = (review.themes_detail?.find((t) => t.polarite === 'negatif')?.libelle || review.themes[0] || 'votre expérience').toLowerCase();
  if (tone === 'chaleureux') {
    return `Bonjour,\n\nUn grand merci d'avoir pris le temps de partager votre retour sur votre passage chez ${businessName}.\n\nNous sommes sincèrement désolés que votre expérience n'ait pas été à la hauteur concernant ${theme}. Toute l'équipe a lu votre message et nous en tenons compte pour nous améliorer.\n\nAu plaisir de vous accueillir à nouveau,\nL'équipe de ${businessName}`;
  }
  if (tone === 'commercial') {
    return `Bonjour,\n\nNous vous remercions pour votre avis sur ${businessName}.\n\nNous regrettons ce qui s'est passé concernant ${theme} : ce n'est pas le niveau que nous visons. Lors de votre prochaine visite, présentez-vous au comptoir en mentionnant cet avis : nous serons heureux de vous offrir une boisson.\n\nCordialement,\nLa direction de ${businessName}`;
  }
  return `Bonjour,\n\nNous vous remercions d'avoir partagé votre retour sur votre venue chez ${businessName}.\n\nNous prenons bonne note de votre remarque concernant ${theme} et l'avons transmise à l'équipe afin d'y remédier.\n\nNous espérons vous accueillir à nouveau dans de meilleures conditions.\n\nSincères salutations,\nLa gérance de ${businessName}`;
}
