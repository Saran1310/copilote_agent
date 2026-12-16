import { useCallback, useEffect, useState } from 'react'

// Charge une ressource GET au montage : { donnees, erreur, chargement, recharger }.
export function useChargement(fonction) {
  const [etat, setEtat] = useState({ donnees: null, erreur: null, chargement: true })

  const charger = useCallback(
    () =>
      fonction()
        .then((donnees) => setEtat({ donnees, erreur: null, chargement: false }))
        .catch((erreur) => setEtat({ donnees: null, erreur, chargement: false })),
    [fonction],
  )

  useEffect(() => {
    charger()
  }, [charger])

  const recharger = () => {
    setEtat((e) => ({ ...e, erreur: null, chargement: true }))
    charger()
  }

  return { ...etat, recharger }
}
