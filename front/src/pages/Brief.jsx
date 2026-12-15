import { Link } from 'react-router-dom'
import { api } from '../api/client'
import Chargement from '../components/Chargement'
import EnteteDePage from '../components/EnteteDePage'
import MessageErreur from '../components/MessageErreur'
import TableauDevis from '../components/TableauDevis'
import { formatDate } from '../format'
import { useChargement } from '../hooks'
import { Alerte } from './Alertes'

// Bonus : GET /api/brief. Le texte vient de l'API, le front ne le réécrit pas.
export default function Brief() {
  const { donnees: brief, erreur, chargement, recharger } = useChargement(api.brief)

  if (chargement) return <Chargement texte="Préparation de votre brief…" />
  if (erreur) return <MessageErreur erreur={erreur} onReessayer={recharger} />

  const alertes = brief.alertes ?? []
  const aValider = brief.devis_a_valider ?? []

  return (
    <section>
      <EnteteDePage titre="Brief du jour">{brief.date ? `Le point du ${formatDate(brief.date)}` : 'Date non renseignée'}</EnteteDePage>

      <div className="carte brief-texte">
        {brief.texte ? <p>{brief.texte}</p> : <p className="vide">Pas de brief rédigé pour aujourd'hui.</p>}
      </div>

      <h2>
        Devis à valider <span className="ref">({aValider.length})</span>
      </h2>
      {aValider.length === 0 ? (
        <p className="vide">Aucun devis n'attend votre validation dans le brief.</p>
      ) : (
        <div className="groupe-statut">
          <TableauDevis devis={aValider} />
        </div>
      )}

      <h2>
        Alertes du jour <span className="ref">({alertes.length})</span>
      </h2>
      {alertes.length === 0 ? (
        <p className="vide">
          Aucune alerte dans le brief. <Link to="/alertes">Voir toutes les alertes</Link>
        </p>
      ) : (
        <ul className="alertes">
          {alertes.map((a) => (
            <Alerte key={a.id} alerte={a} />
          ))}
        </ul>
      )}
    </section>
  )
}
