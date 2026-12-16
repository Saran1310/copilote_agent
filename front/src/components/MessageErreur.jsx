import Bouton from './Bouton'
import Message from './Message'

// Erreur déjà traduite pour Bruno par le client API (le détail est dans la console).
export default function MessageErreur({ erreur, onReessayer }) {
  if (!erreur) return null
  return (
    <Message
      ton="erreur"
      titre="Ça n'a pas fonctionné"
      action={onReessayer && <Bouton variante="discret" onClick={onReessayer}>Réessayer</Bouton>}
    >
      {erreur.message}
    </Message>
  )
}
