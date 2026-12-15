import Icone from './Icone'

const ICONES = { succes: 'ok', info: 'info', attention: 'danger', erreur: 'danger' }

// Bandeau de retour après une action, ou d'information.
export default function Message({ ton = 'info', titre, children, action }) {
  return (
    <div className={`message message-${ton}`} role={ton === 'erreur' ? 'alert' : 'status'}>
      <Icone nom={ICONES[ton]} />
      <div className="message-texte">
        {titre && <strong>{titre}</strong>}
        {children && <div>{children}</div>}
      </div>
      {action}
    </div>
  )
}
