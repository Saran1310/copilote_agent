// Client API unique : toutes les pages passent par ici (contrat, section 4).
// Le front ne calcule aucun montant : il affiche ce que l'API renvoie.

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

// Délais côté navigateur. Le serveur gratuit (Render) met jusqu'à ~50 s à se
// réveiller après une pause : on attend 60 s avant d'abandonner un appel simple.
// Le pré-devis peut prendre jusqu'à 60 s côté API : 65 s avec la marge réseau.
const DELAI_COURT_MS = 60000
const DELAI_LLM_MS = 65000

// Messages pour Bruno, sans jargon. Le détail technique part dans la console.
const MESSAGES = {
  API_INJOIGNABLE: "Le copilote ne répond pas pour le moment. Vérifiez votre connexion, puis réessayez.",
  DELAI_DEPASSE: "Le copilote met trop de temps à répondre. Vos notes sont conservées : vous pouvez réessayer.",
  LLM_DELAI_DEPASSE: "Le copilote a mis plus d'une minute à répondre. Vos notes sont conservées : vous pouvez réessayer.",
  ENTREE_INVALIDE: "Certaines informations sont manquantes ou mal écrites. Vérifiez la saisie, puis réessayez.",
  ROUTE_INTROUVABLE: "Cette fonction n'est pas encore disponible.",
  BASE_INDISPONIBLE: "Vos données (devis, clients) sont momentanément inaccessibles. Réessayez dans quelques minutes.",
  LLM_NON_CONFIGURE: "L'assistant de rédaction n'est pas encore activé. Prévenez la personne qui s'occupe de l'application.",
  LLM_ERREUR: "L'assistant n'a pas pu traiter votre demande. Vos notes sont conservées : réessayez dans un instant.",
  DEVIS_DEJA_TRAITE: "Ce devis a déjà été validé ou rejeté. Rechargez la page pour voir son statut.",
  REPONSE_ILLISIBLE: "Le copilote a renvoyé une réponse incomplète. Réessayez dans un instant.",
}
// Codes dont le message de l'API est déjà écrit pour Bruno (ex. « Le devis D2026-999 n'existe pas. »).
const MESSAGES_API_LISIBLES = new Set(['DEVIS_INTROUVABLE'])
const MESSAGE_PAR_DEFAUT = "Un problème est survenu. Réessayez dans un instant."

export class ErreurApi extends Error {
  constructor(code, message, statut = null) {
    super(message)
    this.code = code
    this.statut = statut
  }
}

function erreurPourBruno(code, messageApi, statut, detail) {
  console.error(`[API] ${code} (HTTP ${statut ?? '—'})`, messageApi ?? '', detail ?? '')
  const message = MESSAGES_API_LISIBLES.has(code) && messageApi ? messageApi : MESSAGES[code] || MESSAGE_PAR_DEFAUT
  return new ErreurApi(code, message, statut)
}

async function appeler(chemin, { methode = 'GET', corps, delaiMs = DELAI_COURT_MS } = {}) {
  const controleur = new AbortController()
  const minuteur = setTimeout(() => controleur.abort(), delaiMs)
  let reponse
  try {
    reponse = await fetch(`${BASE_URL}/api${chemin}`, {
      method: methode,
      headers: corps ? { 'Content-Type': 'application/json' } : undefined,
      body: corps ? JSON.stringify(corps) : undefined,
      signal: controleur.signal,
    })
  } catch (e) {
    if (e.name === 'AbortError') throw erreurPourBruno('DELAI_DEPASSE', null, null, `${methode} ${chemin}`)
    throw erreurPourBruno('API_INJOIGNABLE', null, null, `${methode} ${BASE_URL}/api${chemin} : ${e.message}`)
  } finally {
    clearTimeout(minuteur)
  }

  const donnees = await reponse.json().catch(() => null)
  if (!reponse.ok) {
    // Format d'erreur du contrat : { erreur: { code, message } }
    const err = donnees?.erreur
    throw erreurPourBruno(err?.code || `HTTP_${reponse.status}`, err?.message, reponse.status, `${methode} ${chemin}`)
  }
  if (donnees === null) throw erreurPourBruno('REPONSE_ILLISIBLE', null, reponse.status, `${methode} ${chemin}`)
  return donnees
}

export const api = {
  sante: () => appeler('/sante'),
  tableauDeBord: (annee) => appeler(`/tableau-de-bord${annee ? `?annee=${annee}` : ''}`),
  listerDevis: (statut) => appeler(`/devis${statut ? `?statut=${encodeURIComponent(statut)}` : ''}`),
  devis: (id) => appeler(`/devis/${encodeURIComponent(id)}`),
  preDevis: ({ notes, clientId = null, chantierId = null }) =>
    appeler('/pre-devis', {
      methode: 'POST',
      corps: { notes, client_id: clientId || null, chantier_id: chantierId || null },
      delaiMs: DELAI_LLM_MS,
    }),
  // decision : "valide" ou "rejete" ; lignes : seulement les lignes corrigées, désignées par leur id.
  // dureeValidationMs : temps de relecture de Bruno, enregistré par l'API (contrat §4 et §7).
  valider: (id, decision, lignes = [], dureeValidationMs = null) =>
    appeler(`/devis/${encodeURIComponent(id)}/validation`, {
      methode: 'POST',
      corps: {
        decision,
        lignes,
        valide_par: 'Bruno',
        ...(dureeValidationMs != null && { duree_validation_ms: Math.round(dureeValidationMs) }),
      },
    }),
  question: (question) => appeler('/questions', { methode: 'POST', corps: { question }, delaiMs: DELAI_LLM_MS }),
  alertes: () => appeler('/alertes'),
  brief: () => appeler('/brief'),
}
