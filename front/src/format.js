// Mise en forme pour l'affichage seulement : aucun calcul de montant (contrat, section 4).

export const NON_RENSEIGNE = 'Non renseigné'

// "7920.00" -> "7 920,00 €". Réécriture du texte reçu, sans conversion en nombre :
// aucun arrondi possible (contrat, §5 : le front ne fait qu'afficher).
export function formatEuros(chaine) {
  if (estVide(chaine)) return NON_RENSEIGNE
  const texte = String(chaine).trim()
  const m = /^([-+]?)(\d+)(?:\.(\d+))?$/.exec(texte)
  if (!m) return texte
  const [, signe, entier, decimales = ''] = m
  const milliers = entier.replace(/\B(?=(\d{3})+(?!\d))/g, '\u202f')
  const dec = decimales.length >= 2 ? decimales : decimales.padEnd(2, '0')
  return `${signe === '-' ? '-' : ''}${milliers},${dec}\u00a0€`
}

// "5.5" -> "5,5" ; "2" -> "2"
export function formatDecimal(chaine) {
  if (estVide(chaine)) return NON_RENSEIGNE
  return String(chaine).replace('.', ',')
}

// "0.81" -> "81 %", en déplaçant la virgule dans le texte (pas de calcul flottant).
export function formatTaux(chaine) {
  if (estVide(chaine)) return NON_RENSEIGNE
  const texte = String(chaine).trim()
  if (!/^\d+(\.\d+)?$/.test(texte)) return texte
  const [entier, decimales = ''] = texte.split('.')
  const d = `${decimales}00`
  const avant = `${entier}${d.slice(0, 2)}`.replace(/^0+(?=\d)/, '')
  const apres = d.slice(2).replace(/0+$/, '')
  return `${avant}${apres ? `,${apres}` : ''} %`
}

// "2026-11-28" -> "28/11/2026"
export function formatDate(iso) {
  if (!estDateIso(iso)) return estVide(iso) ? NON_RENSEIGNE : String(iso)
  const [a, m, j] = iso.slice(0, 10).split('-')
  return `${j}/${m}/${a}`
}

export function estDateIso(valeur) {
  return typeof valeur === 'string' && /^\d{4}-\d{2}-\d{2}/.test(valeur) && !Number.isNaN(Date.parse(valeur.slice(0, 10)))
}

// Jours écoulés depuis une date ISO valide, sinon null (jamais inventé).
export function joursDepuis(iso, aujourdhui = new Date()) {
  if (!estDateIso(iso)) return null
  const debut = Date.UTC(...iso.slice(0, 10).split('-').map((x, i) => (i === 1 ? Number(x) - 1 : Number(x))))
  const fin = Date.UTC(aujourdhui.getFullYear(), aujourdhui.getMonth(), aujourdhui.getDate())
  const jours = Math.floor((fin - debut) / 86400000)
  return jours >= 0 ? jours : null
}

export function formatDuree(ms) {
  if (ms === null || ms === undefined) return NON_RENSEIGNE
  const s = Math.round(ms / 1000)
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`
}

export function estVide(valeur) {
  return valeur === null || valeur === undefined || String(valeur).trim() === ''
}

// Texte qui ne porte aucune information (vide ou simple « … »).
export function estSansContenu(valeur) {
  return estVide(valeur) || /^[.…\s]+$/.test(String(valeur))
}

// Statuts du contrat -> libellés pour Bruno.
export const STATUTS = {
  brouillon: { libelle: 'Brouillon', ton: 'neutre' },
  a_valider: { libelle: 'En attente de validation', ton: 'attention' },
  envoye: { libelle: 'Envoyé', ton: 'info' },
  signe: { libelle: 'Signé', ton: 'succes' },
  refuse: { libelle: 'Refusé', ton: 'danger' },
  inconnu: { libelle: 'Statut non renseigné', ton: 'neutre' },
}
export const ORDRE_STATUTS = ['a_valider', 'envoye', 'signe', 'brouillon', 'refuse', 'inconnu']
