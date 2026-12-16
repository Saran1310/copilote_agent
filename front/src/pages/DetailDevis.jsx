import { useCallback, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import Chargement from '../components/Chargement'
import DocumentDevis from '../components/DocumentDevis'
import Icone from '../components/Icone'
import Message from '../components/Message'
import MessageErreur from '../components/MessageErreur'
import { formatDuree } from '../format'
import { useChargement } from '../hooks'

export default function DetailDevis() {
  const { id } = useParams()
  const { donnees, erreur, chargement, recharger } = useChargement(useCallback(() => api.devis(id), [id]))
  const [maj, setMaj] = useState(null)
  const devis = maj?.devis ?? donnees

  return (
    <section>
      <Link to="/devis" className="retour"><Icone nom="retour" taille={18} /> Retour à la liste des devis</Link>
      {chargement && <Chargement texte={`Chargement du devis ${id}…`} />}
      <MessageErreur erreur={erreur} onReessayer={erreur?.code === 'DEVIS_INTROUVABLE' ? undefined : recharger} />
      {maj && (
        <Message ton={maj.decision === 'valide' ? 'succes' : 'info'} titre={maj.decision === 'valide' ? 'Devis validé' : 'Devis rejeté'}>
          {maj.decision === 'valide' ? 'Pensez à le transmettre à votre client.' : "Il ne sera pas transmis au client."}
          <p className="ref">Relu en {formatDuree(maj.relectureMs)}.</p>
        </Message>
      )}
      {devis && <DocumentDevis key={`${devis.id}-${devis.statut}`} devis={devis} onMisAJour={(d, decision, relectureMs) => setMaj({ devis: d, decision, relectureMs })} />}
    </section>
  )
}
