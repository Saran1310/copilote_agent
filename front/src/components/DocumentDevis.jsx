import { useState } from 'react'
import { api } from '../api/client'
import { estVide, formatDecimal, formatDuree, formatEuros, NON_RENSEIGNE } from '../format'
import BadgeStatut from './BadgeStatut'
import Bouton from './Bouton'
import Confirmation from './Confirmation'
import Message from './Message'
import MessageErreur from './MessageErreur'
import { ListeSources } from './Source'

// Un devis tel que renvoyé par l'API (pré-devis, détail ou validation).
// Le front n'additionne rien : les totaux sont ceux de l'API, qui les recalcule
// après les corrections de quantité de Bruno.
// Le temps de relecture (ouverture -> décision) est chronométré pour mesurer le gain (contrat, §7).
export default function DocumentDevis({ devis, onMisAJour }) {
  const aValider = devis.statut === 'a_valider'
  const [quantites, setQuantites] = useState({}) // index de la ligne -> texte saisi
  const [debutRelecture] = useState(() => Date.now())
  const [confirmation, setConfirmation] = useState(null) // 'valide' | 'rejete'
  const [enCours, setEnCours] = useState(false)
  const [erreur, setErreur] = useState(null)

  const lignes = devis.lignes ?? []
  // Corrections = quantités différentes de celles reçues (comparaison de texte, aucun calcul).
  // Clé = index de la ligne : deux lignes du même produit se corrigent séparément.
  const corrections = lignes
    .map((l, i) => ({ l, i }))
    .filter(({ l, i }) => l.produit_ref && quantites[i] !== undefined)
    .map(({ l, i }) => ({ l, i, q: String(quantites[i]).trim().replace(',', '.') }))
    .filter(({ l, q }) => q !== '' && q !== String(l.quantite))
  const saisieInvalide = lignes.some(
    (l, i) => l.produit_ref && quantites[i] !== undefined && !/^\d+([.,]\d+)?$/.test(String(quantites[i]).trim()),
  )

  async function confirmer() {
    const decision = confirmation
    setConfirmation(null)
    setErreur(null)
    setEnCours(true)
    try {
      // Contrat §4 : une ligne corrigée est désignée par son id ; produit_ref seulement si l'API n'a pas donné d'id.
      const lignesCorrigees =
        decision === 'valide'
          ? corrections.map(({ l, q }) => (l.id != null ? { id: l.id, quantite: q } : { produit_ref: l.produit_ref, quantite: q }))
          : []
      // Temps de relecture envoyé à l'API (duree_validation_ms) pour prouver le gain (contrat §7).
      const dureeRelectureMs = Date.now() - debutRelecture
      const nouveau = await api.valider(devis.id, decision, lignesCorrigees, dureeRelectureMs)
      setQuantites({})
      onMisAJour?.(nouveau, decision, dureeRelectureMs)
    } catch (err) {
      setErreur(err)
    } finally {
      setEnCours(false)
    }
  }

  const client = devis.client
  const chantier = devis.chantier
  const detailsChantier = chantier
    ? [
        chantier.ville || null,
        chantier.annee_construction ? `construit en ${chantier.annee_construction}` : null,
        chantier.logement_plus_2_ans === true ? 'logement de plus de 2 ans' : chantier.logement_plus_2_ans === false ? 'logement de moins de 2 ans' : null,
        chantier.depose_totale ? 'dépose totale' : null,
      ].filter(Boolean)
    : []

  return (
    <article className="document-devis" aria-labelledby={`devis-${devis.id}`}>
      <div className="carte">
        <div className="devis-entete">
          <div>
            <h2 id={`devis-${devis.id}`}>
              Devis {devis.id ?? NON_RENSEIGNE} <BadgeStatut statut={devis.statut} />
            </h2>
            <p>
              <strong>{client?.nom || 'Client non renseigné'}</strong>
              {client?.id && <span className="ref"> · {client.id}</span>}
            </p>
            <p className="ref">
              {chantier ? `Chantier ${chantier.id ?? ''} ${detailsChantier.length ? '· ' + detailsChantier.join(' · ') : ''}` : 'Chantier non renseigné'}
            </p>
          </div>
          {!estVide(devis.duree_ms) && <p className="ref">Préparé par le copilote en {formatDuree(devis.duree_ms)}</p>}
        </div>
      </div>

      {devis.points_a_verifier?.length > 0 && (
        <Message ton="attention" titre={`${devis.points_a_verifier.length} point(s) à vérifier`}>
          <ul>
            {devis.points_a_verifier.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
        </Message>
      )}

      <section className="carte" aria-labelledby="titre-prestations">
        <h3 id="titre-prestations">Prestations</h3>
        {lignes.length === 0 ? (
          <p className="vide">Aucune prestation chiffrée dans ce devis.</p>
        ) : (
          <table className="tableau tableau-cartes">
            <thead>
              <tr>
                <th scope="col">Description</th>
                <th scope="col" className="nombre">Quantité</th>
                <th scope="col">Unité</th>
                <th scope="col" className="nombre">Prix unitaire HT</th>
                <th scope="col" className="nombre">TVA</th>
                <th scope="col" className="nombre">Montant HT</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((l, i) => {
                const saisie = quantites[i]
                const modifiee = corrections.some((c) => c.l === l)
                return (
                  <tr key={i} className={modifiee ? 'ligne-modifiee' : undefined}>
                    <td data-label="Description">
                      {l.designation || NON_RENSEIGNE}
                      <div className="ref">
                        {l.produit_ref ? `Réf. ${l.produit_ref}` : l.type_ligne === 'pose' ? "Main-d'œuvre" : 'Sans référence produit'}
                        {l.accord_id && ` · accord ${l.accord_id}`}
                      </div>
                    </td>
                    <td data-label="Quantité" className="nombre">
                      {aValider && l.produit_ref ? (
                        <>
                          <input
                            className="quantite"
                            inputMode="decimal"
                            aria-label={`Quantité pour ${l.designation}`}
                            value={saisie ?? formatDecimal(l.quantite)}
                            onChange={(e) => setQuantites({ ...quantites, [i]: e.target.value })}
                            disabled={enCours}
                          />
                          {modifiee && <div className="ref modif">avant : {formatDecimal(l.quantite)}</div>}
                        </>
                      ) : (
                        formatDecimal(l.quantite)
                      )}
                    </td>
                    <td data-label="Unité">{l.unite || NON_RENSEIGNE}</td>
                    <td data-label="Prix unitaire HT" className="nombre">{formatEuros(l.prix_unitaire_ht)}</td>
                    <td data-label="TVA" className="nombre">{estVide(l.taux_tva) ? NON_RENSEIGNE : `${formatDecimal(l.taux_tva)} %`}</td>
                    <td data-label="Montant HT" className="nombre">{modifiee ? <span className="ref">recalculé à la validation</span> : formatEuros(l.total_ht)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}

        <dl className="totaux">
          <dt>Total HT</dt>
          <dd>{formatEuros(devis.totaux?.total_ht)}</dd>
          <dt>TVA</dt>
          <dd>{formatEuros(devis.totaux?.total_tva)}</dd>
          <dt className="total">Total TTC</dt>
          <dd className="total">{formatEuros(devis.totaux?.total_ttc)}</dd>
        </dl>
        {corrections.length > 0 && (
          <Message ton="info" titre={`${corrections.length} quantité(s) modifiée(s)`}>
            Les totaux affichés sont ceux d'avant vos corrections. Le copilote les recalcule quand vous validez.
          </Message>
        )}
        {saisieInvalide && <Message ton="erreur">Une quantité n'est pas un nombre (exemple : 2 ou 2,5).</Message>}
      </section>

      <div className="deux-colonnes">
        <section className="carte" aria-labelledby="titre-regles">
          <h3 id="titre-regles">Sources utilisées</h3>
          <ListeSources
            vide="Aucune règle indiquée par le copilote : prix et TVA non sourcés, à vérifier."
            sources={(devis.regles_appliquees ?? []).map((r) => ({ type: 'regle', id: r.id, libelle: r.libelle, origine: r.source }))}
          />
        </section>
        <section className="carte" aria-labelledby="titre-mentions">
          <h3 id="titre-mentions">Mentions obligatoires</h3>
          {devis.mentions_obligatoires?.length ? (
            <ul className="mentions">
              {devis.mentions_obligatoires.map((m, i) => (
                <li key={i}>{m}</li>
              ))}
            </ul>
          ) : (
            <p className="vide">Aucune mention obligatoire indiquée.</p>
          )}
        </section>
      </div>

      <MessageErreur erreur={erreur} />
      {aValider && (
        <section className="carte decision" aria-labelledby="titre-decision">
          <h3 id="titre-decision">Votre décision</h3>
          <p>Ce pré-devis n'a été envoyé à personne. Relisez-le, corrigez les quantités si besoin, puis décidez.</p>
          <div className="actions">
            <Bouton variante="valider" icone="ok" onClick={() => setConfirmation('valide')} disabled={enCours || saisieInvalide}>
              {corrections.length ? 'Valider avec mes corrections' : 'Valider le devis'}
            </Bouton>
            <Bouton variante="danger" icone="croix" onClick={() => setConfirmation('rejete')} disabled={enCours}>
              Rejeter
            </Bouton>
          </div>
          {enCours && <p className="ref" role="status">Enregistrement de votre décision…</p>}
        </section>
      )}

      <Confirmation
        ouverte={confirmation === 'valide'}
        titre="Valider ce devis ?"
        libelleConfirmer="Oui, valider"
        variante="valider"
        onConfirmer={confirmer}
        onAnnuler={() => setConfirmation(null)}
      >
        {corrections.length > 0 && (
          <p>
            Vos corrections :{' '}
            {corrections.map(({ l, q }) => `${l.designation} : ${formatDecimal(l.quantite)} → ${formatDecimal(q)}`).join(' ; ')}.
          </p>
        )}
        <p>
          Le devis passera au statut « Envoyé » dans votre suivi. L'application n'envoie rien au client : c'est vous qui
          lui transmettez le devis.
        </p>
      </Confirmation>
      <Confirmation
        ouverte={confirmation === 'rejete'}
        titre="Rejeter ce pré-devis ?"
        libelleConfirmer="Oui, rejeter"
        variante="danger"
        onConfirmer={confirmer}
        onAnnuler={() => setConfirmation(null)}
      >
        <p>Il passera au statut « Refusé » et ne sera pas transmis au client.</p>
      </Confirmation>
    </article>
  )
}
