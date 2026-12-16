import { estSansContenu } from '../format'
import Icone from './Icone'

const TYPES = { regle: 'Règle', produit: 'Produit', accord: 'Accord', fournisseur: 'Fournisseur', document: 'Document' }

// Une source documentaire (POST /api/questions) ou une règle appliquée (pré-devis).
// fichier, page_ou_ligne et extrait peuvent manquer : on le dit au lieu d'inventer.
export default function Source({ type, id, libelle, extrait, fichier, page_ou_ligne: page, origine }) {
  const reference = [fichier, page].filter((x) => !estSansContenu(x)).join(', ')
  return (
    <li className="source">
      <div className="source-entete">
        <Icone nom="source" taille={18} />
        <span className="badge badge-neutre">{TYPES[type] || 'Source'}</span>
        <strong>{libelle || 'Sans titre'}</strong>
        {id && <span className="ref">{id}</span>}
      </div>
      {type === 'document' && (
        <div className="ref">{reference || 'Emplacement dans le document non précisé'}</div>
      )}
      {origine !== undefined && (
        <div className="ref">Texte de référence : {estSansContenu(origine) ? 'non précisé' : origine}</div>
      )}
      {extrait !== undefined &&
        (estSansContenu(extrait) ? (
          <p className="ref">Extrait non disponible pour cette source.</p>
        ) : (
          <blockquote>{extrait}</blockquote>
        ))}
    </li>
  )
}

export function ListeSources({ sources, vide = 'Aucune source.' }) {
  if (!sources?.length) return <p className="vide">{vide}</p>
  return (
    <ul className="sources">
      {sources.map((s, i) => (
        <Source key={`${s.id}-${i}`} {...s} />
      ))}
    </ul>
  )
}
