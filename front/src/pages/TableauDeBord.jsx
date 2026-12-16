import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import CarteIndicateur from '../components/CarteIndicateur'
import Chargement from '../components/Chargement'
import EnteteDePage from '../components/EnteteDePage'
import MessageErreur from '../components/MessageErreur'
import TableauDevis from '../components/TableauDevis'
import { formatEuros, formatTaux, NON_RENSEIGNE, ORDRE_STATUTS, STATUTS } from '../format'
import { useChargement } from '../hooks'

export default function TableauDeBord() {
  const tdb = useChargement(api.tableauDeBord)
  const devis = useChargement(useCallback(() => api.listerDevis(), []))
  const alertes = useChargement(api.alertes)

  const nb = (statut) => tdb.donnees?.par_statut?.[statut] ?? NON_RENSEIGNE
  // Alertes importantes = niveau « urgent » ou « attention » renvoyées par l'API.
  const parStatut = devis.donnees ? groupes(devis.donnees) : {}
  const statuts = ORDRE_STATUTS.filter((s) => parStatut[s]).concat(Object.keys(parStatut).filter((s) => !ORDRE_STATUTS.includes(s)))
  const nbAlertes = alertes.donnees ? alertes.donnees.filter((a) => a.niveau === 'urgent' || a.niveau === 'attention').length : null

  return (
    <section>
      <EnteteDePage titre="Tableau de bord">
        Votre activité {tdb.donnees?.periode ? `en ${tdb.donnees.periode}` : ''} en un coup d'œil.
      </EnteteDePage>

      {tdb.chargement && <Chargement texte="Chargement de vos indicateurs…" />}
      <MessageErreur erreur={tdb.erreur} onReessayer={tdb.recharger} />
      {tdb.donnees && (
        <>
          <div className="indicateurs">
            <CarteIndicateur icone="crayon" ton="attention" titre="À valider" valeur={nb('a_valider')} aide="pré-devis qui attendent votre décision" />
            <CarteIndicateur icone="devis" ton="info" titre="En attente de réponse" valeur={nb('envoye')} aide="devis envoyés, sans réponse du client" />
            <CarteIndicateur icone="ok" ton="succes" titre="Signés" valeur={nb('signe')} aide={`taux de signature : ${formatTaux(tdb.donnees.taux_signature)}`} />
            <Link to="/alertes" className="lien-carte">
              <CarteIndicateur
                icone="alerte"
                ton={nbAlertes ? 'danger' : 'neutre'}
                titre="Alertes importantes"
                valeur={alertes.chargement ? '…' : nbAlertes ?? 'Indisponible'}
                aide="à traiter, voir la page Alertes"
              />
            </Link>
          </div>
          <div className="indicateurs indicateurs-secondaires">
            <CarteIndicateur titre="CA signé HT" valeur={formatEuros(tdb.donnees.ca_signe_ht)} />
            <CarteIndicateur titre="CA prévu HT" valeur={formatEuros(tdb.donnees.ca_prevu_ht)} aide="total des devis envoyés, non pondéré" />
            <CarteIndicateur titre="Devis sur la période" valeur={tdb.donnees.nb_devis ?? NON_RENSEIGNE} />
          </div>
        </>
      )}

      <h2>Vos devis par statut</h2>
      {devis.chargement && <Chargement texte="Chargement de vos devis…" />}
      <MessageErreur erreur={devis.erreur} onReessayer={devis.recharger} />
      {devis.donnees &&
        (devis.donnees.length === 0 ? (
          <p className="vide">Aucun devis pour le moment.</p>
        ) : (
          statuts.map((s) => (
              <section key={s} className="groupe-statut" aria-labelledby={`groupe-${s}`}>
                <h3 id={`groupe-${s}`}>
                  {STATUTS[s]?.libelle ?? s} <span className="ref">({parStatut[s].length})</span>
                </h3>
                <TableauDevis devis={parStatut[s]} />
              </section>
            ))
        ))}
    </section>
  )
}

function groupes(liste) {
  return liste.reduce((acc, d) => {
    const s = d.statut || 'inconnu'
    ;(acc[s] ||= []).push(d)
    return acc
  }, {})
}
