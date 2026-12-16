import { NavLink, Outlet } from 'react-router-dom'
import { api } from '../api/client'
import { useChargement } from '../hooks'
import Icone from './Icone'

const LIENS = [
  { to: '/', libelle: 'Tableau de bord', court: 'Accueil', icone: 'tableau', fin: true },
  { to: '/brief', libelle: 'Brief du jour', court: 'Brief', icone: 'soleil' },
  { to: '/devis', libelle: 'Devis', icone: 'liste' },
  { to: '/pre-devis', libelle: 'Pré-devis', court: 'Pré-devis', icone: 'devis' },
  { to: '/questions', libelle: 'Questions', icone: 'question' },
  { to: '/alertes', libelle: 'Alertes', icone: 'alerte' },
]

const AUJOURDHUI = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date())

// Barre latérale sur ordinateur, barre d'onglets en bas sur téléphone.
export default function MiseEnPage() {
  return (
    <div className="cadre">
      <a href="#contenu" className="aller-au-contenu">Aller au contenu</a>
      <aside className="barre-laterale">
        <div className="barre-interieur">
        <div className="marque">
          <span className="marque-logo" aria-hidden="true">AB</span>
          <span>
            <span className="marque-nom">Ateliers Bruno</span>
            <span className="marque-sous">Copilote</span>
          </span>
        </div>
        <nav aria-label="Navigation principale">
          {LIENS.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.fin} className="lien-nav" aria-label={l.libelle}>
              <Icone nom={l.icone} />
              <span className="libelle-long" aria-hidden="true">{l.libelle}</span>
              <span className="libelle-court" aria-hidden="true">{l.court ?? l.libelle}</span>
            </NavLink>
          ))}
        </nav>
        </div>
      </aside>
      <div className="colonne">
        <header className="entete">
          <div>
            <div className="entete-bonjour">Bonjour Bruno</div>
            <div className="entete-contexte">Menuiserie RGE · {AUJOURDHUI}</div>
          </div>
          <EtatConnexion />
        </header>
        <main id="contenu" className="contenu" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

// GET /api/sante : rassure Bruno sur la connexion, sans jargon.
function EtatConnexion() {
  const { donnees, erreur, chargement } = useChargement(api.sante)
  if (chargement) return <span className="connexion">Connexion…</span>
  if (erreur || donnees?.statut !== 'ok') return <span className="connexion ko">Copilote hors ligne</span>
  return (
    <span className="connexion ok" title={`Base : ${donnees.base} · Graphe : ${donnees.graphe} · IA : ${donnees.llm}`}>
      {/* Les données du cas sont fictives ; « partiel » : une partie des réponses (brief) reste un exemple. */}
      {['fictif', 'partiel'].includes(donnees.mode) ? 'Copilote en ligne · données de démonstration' : 'Copilote en ligne'}
    </span>
  )
}
