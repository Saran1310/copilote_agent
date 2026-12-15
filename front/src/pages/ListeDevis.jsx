import { useCallback } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import Chargement from '../components/Chargement'
import EnteteDePage from '../components/EnteteDePage'
import MessageErreur from '../components/MessageErreur'
import TableauDevis from '../components/TableauDevis'
import { ORDRE_STATUTS, STATUTS } from '../format'
import { useChargement } from '../hooks'

// GET /api/devis?statut= : le filtre est fait par l'API, pas par le front.
export default function ListeDevis() {
  const [params, setParams] = useSearchParams()
  const statut = params.get('statut') || ''
  const { donnees, erreur, chargement, recharger } = useChargement(useCallback(() => api.listerDevis(statut || undefined), [statut]))

  return (
    <section>
      <EnteteDePage titre="Devis">Tous vos devis. Choisissez un statut pour filtrer, ou ouvrez un devis pour le détail.</EnteteDePage>

      <div className="filtres" role="group" aria-label="Filtrer par statut">
        {['', ...ORDRE_STATUTS].map((s) => (
          <button
            key={s || 'tous'}
            type="button"
            className="puce"
            aria-pressed={statut === s}
            onClick={() => setParams(s ? { statut: s } : {})}
          >
            {s ? STATUTS[s].libelle : 'Tous'}
          </button>
        ))}
      </div>

      {chargement && <Chargement texte="Chargement de vos devis…" />}
      <MessageErreur erreur={erreur} onReessayer={recharger} />
      {donnees && (
        <>
          <p className="ref">
            {donnees.length} devis{statut ? ` « ${STATUTS[statut]?.libelle ?? statut} »` : ''}
          </p>
          <div className="groupe-statut">
            <TableauDevis
              devis={donnees}
              vide={statut ? 'Aucun devis avec ce statut.' : 'Aucun devis pour le moment.'}
            />
          </div>
        </>
      )}
      <p>
        <Link to="/pre-devis">Préparer un nouveau pré-devis</Link>
      </p>
    </section>
  )
}
