import Icone from './Icone'

export default function CarteIndicateur({ titre, valeur, aide, icone, ton = 'neutre' }) {
  return (
    <div className={`carte indicateur indicateur-${ton}`}>
      <div className="indicateur-titre">
        {icone && <Icone nom={icone} taille={18} />} {titre}
      </div>
      <div className="indicateur-valeur">{valeur}</div>
      {aide && <div className="indicateur-aide">{aide}</div>}
    </div>
  )
}
