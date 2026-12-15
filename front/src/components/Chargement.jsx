export default function Chargement({ texte = 'Chargement en cours…' }) {
  return (
    <p className="chargement" role="status">
      <span className="roue" aria-hidden="true" /> {texte}
    </p>
  )
}
