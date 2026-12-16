import { useEffect } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router-dom'
import MiseEnPage from './components/MiseEnPage'
import Alertes from './pages/Alertes'
import Brief from './pages/Brief'
import DetailDevis from './pages/DetailDevis'
import ListeDevis from './pages/ListeDevis'
import PreDevis from './pages/PreDevis'
import Questions from './pages/Questions'
import TableauDeBord from './pages/TableauDeBord'

const TITRES = { '/': 'Tableau de bord', '/brief': 'Brief du jour', '/devis': 'Devis', '/pre-devis': 'Pré-devis', '/questions': 'Questions', '/alertes': 'Alertes' }

export default function App() {
  const { pathname } = useLocation()
  useEffect(() => {
    document.title = `${TITRES[pathname] ?? 'Devis'} · Ateliers Bruno`
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <Routes>
      <Route element={<MiseEnPage />}>
        <Route path="/" element={<TableauDeBord />} />
        <Route path="/pre-devis" element={<PreDevis />} />
        <Route path="/questions" element={<Questions />} />
        <Route path="/alertes" element={<Alertes />} />
        <Route path="/brief" element={<Brief />} />
        <Route path="/devis" element={<ListeDevis />} />
        <Route path="/devis/:id" element={<DetailDevis />} />
        <Route path="*" element={<p>Cette page n'existe pas. <Link to="/">Retour au tableau de bord</Link></p>} />
      </Route>
    </Routes>
  )
}
