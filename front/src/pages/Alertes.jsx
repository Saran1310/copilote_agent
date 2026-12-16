import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import Bouton from '../components/Bouton'
import { BadgeNiveau } from '../components/BadgeStatut'
import Chargement from '../components/Chargement'
import EnteteDePage from '../components/EnteteDePage'
import Icone from '../components/Icone'
import MessageErreur from '../components/MessageErreur'
import { formatDate, joursDepuis } from '../format'
import { useChargement } from '../hooks'

const ORDRE = { urgent: 0, attention: 1, info: 2 }
const CATEGORIES = [
  { titre: 'Accords fournisseurs', types: ['accord_expire', 'hors_accord'] },
  { titre: 'Devis sans réponse', types: ['devis_sans_reponse'] },
]
// Au-delà, les devis sans réponse sont repliés : avec les vraies données, ils sont une trentaine.
const NB_DEVIS_VISIBLES = 5

export default function Alertes() {
  const alertes = useChargement(api.alertes)
  const [tousLesDevis, setTousLesDevis] = useState(false)

  if (alertes.chargement) return <Chargement texte="Chargement de vos alertes…" />
  if (alertes.erreur) return <MessageErreur erreur={alertes.erreur} onReessayer={alertes.recharger} />

  const triees = [...alertes.donnees].sort((a, b) => (ORDRE[a.niveau] ?? 9) - (ORDRE[b.niveau] ?? 9))
  const connus = new Set(CATEGORIES.flatMap((c) => c.types))
  const autres = triees.filter((a) => !connus.has(a.type))

  return (
    <section>
      <EnteteDePage titre="Alertes">Ce qui demande votre attention, du plus urgent au moins urgent.</EnteteDePage>
      {triees.length === 0 && <p className="vide">Aucune alerte : tout est à jour.</p>}
      {CATEGORIES.map((c) => {
        const liste = triees.filter((a) => c.types.includes(a.type))
        const sontDesDevis = c.types.includes('devis_sans_reponse')
        // Devis : les plus anciens d'abord (date ISO, comparaison de texte) ; repliés au-delà de NB_DEVIS_VISIBLES.
        const ordonnee = sontDesDevis ? [...liste].sort((a, b) => (a.date_envoi ?? '9').localeCompare(b.date_envoi ?? '9')) : liste
        const visibles = sontDesDevis && !tousLesDevis ? ordonnee.slice(0, NB_DEVIS_VISIBLES) : ordonnee
        const caches = ordonnee.length - visibles.length
        return (
          <section key={c.titre} aria-labelledby={`cat-${c.types[0]}`}>
            <h2 id={`cat-${c.types[0]}`}>
              {c.titre} <span className="ref">({liste.length})</span>
            </h2>
            {sontDesDevis && liste.length > NB_DEVIS_VISIBLES && (
              <p className="aide">
                {liste.length} devis envoyés attendent une réponse depuis plus de 15 jours. Les plus anciens sont en premier.
              </p>
            )}
            {liste.length === 0 ? (
              <p className="vide">Rien à signaler.</p>
            ) : (
              <ul className="alertes">
                {visibles.map((a) => (
                  <Alerte key={a.id} alerte={a} />
                ))}
              </ul>
            )}
            {sontDesDevis && liste.length > NB_DEVIS_VISIBLES && (
              <Bouton variante="discret" onClick={() => setTousLesDevis(!tousLesDevis)} aria-expanded={tousLesDevis}>
                {tousLesDevis ? 'Réduire la liste' : `Voir les ${caches} autres devis`}
              </Bouton>
            )}
          </section>
        )
      })}
      {autres.length > 0 && (
        <section>
          <h2>Autres alertes</h2>
          <ul className="alertes">
            {autres.map((a) => (
              <Alerte key={a.id} alerte={a} />
            ))}
          </ul>
        </section>
      )}
    </section>
  )
}

export function Alerte({ alerte: a }) {
  const estDevis = a.cible?.type === 'devis'
  // date_envoi est fournie par l'API pour les devis sans réponse (contrat §4).
  const jours = estDevis ? joursDepuis(a.date_envoi) : null

  return (
    <li className={`carte alerte alerte-${a.niveau}`}>
      <div className="alerte-entete">
        <BadgeNiveau niveau={a.niveau} />
        {a.cible?.id && <strong>{estDevis ? `Devis ${a.cible.id}` : a.cible.id}</strong>}
      </div>
      <p>{a.message || 'Détail non renseigné.'}</p>
      <dl className="alerte-details">
        {a.type !== 'devis_sans_reponse' && (
          <>
            <dt><Icone nom="calendrier" taille={16} /> {a.type === 'hors_accord' ? 'Accord expiré le' : 'Expire le'}</dt>
            <dd>{a.date_echeance ? formatDate(a.date_echeance) : 'Date non renseignée'}</dd>
          </>
        )}
        {estDevis && (
          <>
            <dt><Icone nom="calendrier" taille={16} /> Envoyé le</dt>
            <dd>
              {a.date_envoi ? formatDate(a.date_envoi) : 'Date non renseignée'}
              {jours !== null && ` · il y a ${jours} jour${jours > 1 ? 's' : ''}`}
            </dd>
          </>
        )}
      </dl>
      <div className="alerte-action">
        <span className="ref">Action conseillée :</span>{' '}
        {a.type === 'devis_sans_reponse' ? (
          <>
            relancer le client.{' '}
            {a.cible?.id && <Link to={`/devis/${encodeURIComponent(a.cible.id)}`}>Voir le devis</Link>}
          </>
        ) : a.type === 'hors_accord' ? (
          'choisir un produit sous accord ou renégocier avec ce fournisseur.'
        ) : (
          'contacter le fournisseur pour renouveler l’accord avant l’échéance.'
        )}
      </div>
    </li>
  )
}
