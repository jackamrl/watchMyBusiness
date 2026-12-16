/**
 * Politesse de Watchy quand l'API ne répond pas (règles locales du navigateur) :
 * « hello », « merci », « qui es-tu ? » ne doivent pas déclencher le résumé de la semaine.
 * Une salutation suivie d'une vraie question (« bonjour, quel est mon problème ? ») renvoie
 * null : c'est la question qui compte.
 */

const normaliser = (s: string) =>
  s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[!?.,:;)(]+/g, ' ')
    .split(/\s+/).filter(Boolean).join(' ');

const SALUTS = ['bonjour', 'salut', 'coucou', 'hello', 'bonsoir', 'hey', 'hi', 'yo', 're', 'slt', 'bjr',
  'cc', 'wesh', 'salam', 'hola', 'kikou', 'allo', 'rebonjour', 'good morning', 'good evening', 'hey there',
  'hi there'];
const MERCIS = ['merci', 'thanks', 'thank you', 'thx', 'mci'];
const OKS = ['ok', 'okay', "d'accord", 'parfait', 'super', 'genial', 'top', 'nickel', 'cool', 'ca marche',
  'bien recu', 'compris', 'entendu', 'great', 'perfect', 'tres bien', 'excellent', 'impec', 'note'];
const BYES = ['bonne journee', 'bonne soiree', 'bonne nuit', 'a plus', 'a+', 'a demain', 'bye', 'au revoir',
  'a bientot', 'ciao', 'see you', 'a la prochaine'];
const AIDE = ['qui es tu', 'qui es-tu', "t'es qui", 'tu es qui', 'que sais tu faire', 'que sais-tu faire',
  'tu sers a quoi', 'aide', 'help', 'what can you do', 'comment ca marche', 'presente toi', 'presente-toi',
  'tu fais quoi', 'tu es une ia', 'tu es un robot'];
const REMPLISSAGE = new Set(['watchy', 'toi', 'a', 'vous', 'beaucoup', 'bien', 'encore', 'et', 'pour', 'tout',
  'l\'info', 'ta', 'reponse', 'ca', 'va', 'tu', 'vas', 'comment', 'how', 'are', 'you', 'mille', 'fois',
  'infiniment', 'un', 'grand', 'c\'est', 'clair', 'the', 'info', 'much', 'so', 'l\'ami', 'le', 'la']);

/** Vrai si, une fois les mots de politesse retirés, il ne reste rien (pas de vraie question). */
function quePolitesse(q: string, listes: string[][]): boolean {
  let reste = ` ${q} `;
  for (const mot of listes.flat().sort((a, b) => b.length - a.length)) {
    while (reste.includes(` ${mot} `)) reste = reste.split(` ${mot} `).join('  ');
  }
  return reste.split(' ').filter((m) => m && !REMPLISSAGE.has(m)).length === 0;
}

export function politesse(question: string, businessName: string, weekLabel: string): string | null {
  const q = normaliser(question);
  if (!q) return null;
  const semaine = /^semaine/i.test(weekLabel) ? weekLabel : `semaine ${weekLabel}`;
  const offre = `le résumé de la ${semaine}, le problème n°1, l'avis des clients sur un thème ` +
    '(attente, prix, service…) ou la comparaison avec la semaine précédente';
  if (AIDE.some((a) => q === a || q.endsWith(` ${a}`) || q.startsWith(`${a} `))) {
    return `Je suis Watchy, l'assistant de **${businessName}**. Je lis vos avis classés par notre modèle ` +
      `et je vous donne ${offre}.`;
  }
  if (!quePolitesse(q, [SALUTS, MERCIS, OKS, BYES])) return null;
  if (MERCIS.some((m) => q.includes(m))) return `Avec plaisir ! Je reste là si vous voulez ${offre}.`;
  if (BYES.some((m) => q.includes(m))) {
    const fin = q.includes('soiree') ? 'Bonne soirée' : q.includes('nuit') ? 'Bonne nuit' : 'Bonne journée';
    return `${fin} ! Revenez quand vous voulez faire le point sur vos avis.`;
  }
  if (OKS.some((m) => q === m || q.startsWith(`${m} `))) return `Parfait ! Une autre question ? Je peux vous donner ${offre}.`;
  const caVa = q.includes('ca va') || q.includes('vas bien') || q.includes('how are you');
  return `Bonjour !${caVa ? ' Très bien, merci.' : ''} Je suis Watchy, l'assistant de **${businessName}**. ` +
    `Je peux vous donner ${offre}. Que voulez-vous savoir ?`;
}
