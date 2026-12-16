import { useEffect, useState } from 'react'
import { api } from '../api/client'
import Bouton from '../components/Bouton'
import DocumentDevis from '../components/DocumentDevis'
import EnteteDePage from '../components/EnteteDePage'
import Message from '../components/Message'
import MessageErreur from '../components/MessageErreur'
import { estVide, formatDuree } from '../format'

const DELAI_ANNONCE_S = 60

export default function PreDevis() {
  const [notes, setNotes] = useState('')
  const [clientId, setClientId] = useState('')
  const [chantierId, setChantierId] = useState('')
  const [devis, setDevis] = useState(null)
  const [decision, setDecision] = useState(null)
  const [mesure, setMesure] = useState(null) // { preparationMs, relectureMs }
  const [erreur, setErreur] = useState(null)
  const [enCours, setEnCours] = useState(false)

  async function generer(e) {
    e.preventDefault()
    setErreur(null)
    setDevis(null)
    setDecision(null)
    setMesure(null)
    setEnCours(true)
    try {
      setDevis(await api.preDevis({ notes, clientId: clientId.trim(), chantierId: chantierId.trim() }))
    } catch (err) {
      setErreur(err)
    } finally {
      setEnCours(false)
    }
  }

  function nouveau() {
    setDevis(null)
    setDecision(null)
    setMesure(null)
    setNotes('')
    setClientId('')
    setChantierId('')
  }

  return (
    <section>
      <EnteteDePage titre="Pré-devis">
        Collez vos notes de chantier : le copilote prépare un pré-devis chiffré. Rien n'est transmis au client sans votre validation.
      </EnteteDePage>

      {!devis && (
        <form onSubmit={generer} className="carte formulaire">
          <label htmlFor="notes">Vos notes de chantier</label>
          <p className="aide" id="aide-notes">
            Indiquez le client, la ville, l'année de construction du logement, les ouvrages (type, matériau, dimensions, quantité)
            et l'état du chantier (dépose, étage…). Écrivez comme d'habitude, abréviations comprises.
          </p>
          <textarea
            id="notes"
            rows={8}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            aria-describedby="aide-notes"
            placeholder="Ex. : visite Gaudin 14/10. cuisine fenêtre 2v pvc blanc 115x125. maison 1978, dépose totale…"
            disabled={enCours}
            required
          />
          <details className="facultatif">
            <summary>Préciser le client ou le chantier (facultatif)</summary>
            <div className="deux-colonnes">
              <div>
                <label htmlFor="client">N° client</label>
                <input id="client" value={clientId} onChange={(e) => setClientId(e.target.value)} placeholder="CLI-007" disabled={enCours} />
              </div>
              <div>
                <label htmlFor="chantier">N° chantier</label>
                <input id="chantier" value={chantierId} onChange={(e) => setChantierId(e.target.value)} placeholder="CHA-031" disabled={enCours} />
              </div>
            </div>
            <p className="aide">Sans ces numéros, le copilote les déduit de vos notes et vous le signale.</p>
          </details>
          <div className="actions">
            <Bouton type="submit" icone="devis" disabled={enCours || !notes.trim()}>
              Générer mon pré-devis
            </Bouton>
          </div>
        </form>
      )}

      {enCours && <Attente />}
      <MessageErreur erreur={erreur} />

      {decision && (
        <Message ton={decision === 'valide' ? 'succes' : 'info'} titre={decision === 'valide' ? 'Devis validé' : 'Pré-devis rejeté'}
          action={<Bouton variante="discret" onClick={nouveau}>Nouveau pré-devis</Bouton>}>
          {decision === 'valide'
            ? "Il apparaît comme « Envoyé » dans votre suivi. Pensez à le transmettre à votre client."
            : "Il ne sera pas transmis au client."}
          {mesure && (
            <p className="ref">
              {estVide(mesure.preparationMs) ? '' : `Préparé par le copilote en ${formatDuree(mesure.preparationMs)}, `}
              relu en {formatDuree(mesure.relectureMs)}.
            </p>
          )}
        </Message>
      )}

      {devis && (
        <>
          {!decision && devis.statut === 'a_valider' && (
            <Message ton="info" titre="Pré-devis prêt" action={<Bouton variante="discret" onClick={nouveau}>Recommencer</Bouton>}>
              Vérifiez chaque ligne ci-dessous avant de décider. Il n'a été envoyé à personne.
            </Message>
          )}
          <DocumentDevis
            key={`${devis.id}-${devis.statut}`}
            devis={devis}
            onMisAJour={(nouveauDevis, d, relectureMs) => {
              setMesure({ preparationMs: devis.duree_ms, relectureMs })
              setDevis(nouveauDevis)
              setDecision(d)
            }}
          />
        </>
      )}
    </section>
  )
}

// Compteur purement informatif : la fin vient uniquement de la réponse de l'API.
function Attente() {
  const [secondes, setSecondes] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setSecondes((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [])
  const depasse = secondes >= DELAI_ANNONCE_S
  return (
    <div className="carte attente" role="status" aria-live="polite">
      <div className="attente-ligne">
        <span className="roue" aria-hidden="true" />
        <strong>{depasse ? 'Le copilote termine, encore quelques secondes…' : 'Le copilote lit vos notes et chiffre le pré-devis…'}</strong>
      </div>
      <div className="progression" aria-hidden="true">
        <div style={{ width: `${Math.min(100, (secondes / DELAI_ANNONCE_S) * 100)}%` }} />
      </div>
      <p className="ref">
        {secondes} s écoulée{secondes > 1 ? 's' : ''} · cela prend en général moins d'une minute. Vous pouvez rester sur cette page.
      </p>
    </div>
  )
}
