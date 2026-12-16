import { STATUTS } from '../format'

export default function BadgeStatut({ statut }) {
  const s = STATUTS[statut] || { libelle: statut || 'Statut non renseigné', ton: 'neutre' }
  return <span className={`badge badge-${s.ton}`}>{s.libelle}</span>
}

export function BadgeNiveau({ niveau }) {
  const n = { urgent: ['Urgent', 'danger'], attention: ['À surveiller', 'attention'], info: ['Pour information', 'info'] }[niveau]
  return <span className={`badge badge-${n ? n[1] : 'neutre'}`}>{n ? n[0] : niveau || 'Niveau non renseigné'}</span>
}
