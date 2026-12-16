import { Link } from 'react-router-dom'
import { formatDate, formatEuros, NON_RENSEIGNE } from '../format'
import BadgeStatut from './BadgeStatut'

// Liste de devis (format de derniers_devis / GET /api/devis). Devient des cartes sur mobile.
export default function TableauDevis({ devis, vide = 'Aucun devis.' }) {
  if (!devis?.length) return <p className="vide">{vide}</p>
  return (
    <table className="tableau tableau-cartes">
      <thead>
        <tr>
          <th scope="col">N° de devis</th>
          <th scope="col">Client</th>
          <th scope="col">Statut</th>
          <th scope="col" className="nombre">Montant HT</th>
          <th scope="col">Envoyé le</th>
        </tr>
      </thead>
      <tbody>
        {devis.map((d) => (
          <tr key={d.id}>
            <td data-label="N° de devis">
              <Link to={`/devis/${encodeURIComponent(d.id)}`}>{d.id}</Link>
            </td>
            <td data-label="Client">{d.client || NON_RENSEIGNE}</td>
            <td data-label="Statut"><BadgeStatut statut={d.statut} /></td>
            <td data-label="Montant HT" className="nombre">{formatEuros(d.total_ht)}</td>
            <td data-label="Envoyé le">{d.date_envoi ? formatDate(d.date_envoi) : 'Pas encore envoyé'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
