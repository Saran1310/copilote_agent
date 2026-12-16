import { useEffect, useState } from 'react'

// Au-delà de quelques secondes, on explique l'attente : le serveur peut être en train de se réveiller.
const DELAI_PATIENCE_MS = 8000

export default function Chargement({ texte = 'Chargement en cours…' }) {
  const [long, setLong] = useState(false)
  useEffect(() => {
    const t = setTimeout(() => setLong(true), DELAI_PATIENCE_MS)
    return () => clearTimeout(t)
  }, [])
  return (
    <p className="chargement" role="status">
      <span className="roue" aria-hidden="true" /> {texte}
      {long && <span className="ref"> Le copilote se réveille après une pause, cela peut prendre jusqu'à une minute.</span>}
    </p>
  )
}