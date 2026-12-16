import { useEffect, useRef } from 'react'
import Bouton from './Bouton'

// Fenêtre de confirmation avant une action importante (élément <dialog> natif :
// focus piégé, touche Échap pour annuler).
export default function Confirmation({ ouverte, titre, children, libelleConfirmer, variante = 'principal', onConfirmer, onAnnuler }) {
  const ref = useRef(null)

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (ouverte && !d.open) d.showModal()
    if (!ouverte && d.open) d.close()
  }, [ouverte])

  return (
    <dialog ref={ref} className="confirmation" aria-labelledby="confirmation-titre" onCancel={onAnnuler}>
      <h2 id="confirmation-titre">{titre}</h2>
      <div className="confirmation-texte">{children}</div>
      <div className="actions">
        <Bouton variante={variante} onClick={onConfirmer}>{libelleConfirmer}</Bouton>
        <Bouton variante="discret" onClick={onAnnuler} autoFocus>Annuler</Bouton>
      </div>
    </dialog>
  )
}
