import Icone from './Icone'

// variante : principal (bleu), valider (vert), danger (rouge, contour), discret (contour)
export default function Bouton({ variante = 'principal', icone, children, type = 'button', ...props }) {
  return (
    <button type={type} className={`bouton bouton-${variante}`} {...props}>
      {icone && <Icone nom={icone} />}
      <span>{children}</span>
    </button>
  )
}
