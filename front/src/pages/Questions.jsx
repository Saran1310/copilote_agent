import { useState } from 'react'
import { api } from '../api/client'
import Bouton from '../components/Bouton'
import Chargement from '../components/Chargement'
import EnteteDePage from '../components/EnteteDePage'
import Message from '../components/Message'
import MessageErreur from '../components/MessageErreur'
import { ListeSources } from '../components/Source'

const EXEMPLES = [
  'Quelle TVA pour des fenêtres dans une maison de 1978 ?',
  "Quelles conditions pour la TVA à 5,5 % sur une porte d'entrée ?",
  "Quel accord fournisseur s'applique aux fenêtres PVC ?",
]

export default function Questions() {
  const [question, setQuestion] = useState('')
  const [echanges, setEchanges] = useState([]) // { question, resultat } du plus récent au plus ancien
  const [erreur, setErreur] = useState(null)
  const [enCours, setEnCours] = useState(false)

  async function poser(texte) {
    const q = texte.trim()
    if (!q) return
    setErreur(null)
    setEnCours(true)
    try {
      const resultat = await api.question(q)
      setEchanges((e) => [{ question: q, resultat }, ...e])
      setQuestion('')
    } catch (err) {
      setErreur(err)
    } finally {
      setEnCours(false)
    }
  }

  return (
    <section>
      <EnteteDePage titre="Questions">
        Posez votre question comme à un collègue. Chaque réponse indique d'où elle vient : règles, produits, accords ou documents.
      </EnteteDePage>

      <form
        className="carte formulaire"
        onSubmit={(e) => {
          e.preventDefault()
          poser(question)
        }}
      >
        <label htmlFor="question">Votre question</label>
        <div className="ligne-saisie">
          <input
            id="question"
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ex. : quelle TVA pour des fenêtres dans une maison de 1978 ?"
            disabled={enCours}
            required
          />
          <Bouton type="submit" icone="question" disabled={enCours || !question.trim()}>
            Demander
          </Bouton>
        </div>
        {echanges.length === 0 && (
          <div className="exemples">
            <span className="ref">Exemples :</span>
            {EXEMPLES.map((ex) => (
              <button key={ex} type="button" className="puce" onClick={() => poser(ex)} disabled={enCours}>
                {ex}
              </button>
            ))}
          </div>
        )}
      </form>

      {enCours && <Chargement texte="Le copilote cherche dans vos règles et documents…" />}
      <MessageErreur erreur={erreur} />

      {echanges.map(({ question: q, resultat }, i) => (
        <Reponse key={echanges.length - i} question={q} resultat={resultat} />
      ))}
    </section>
  )
}

function Reponse({ question, resultat }) {
  const sources = resultat.sources ?? []
  // Le contrat promet : jamais de réponse sans source. Si c'est quand même le cas, on prévient.
  const sourcee = resultat.trouve && sources.length > 0
  return (
    <article className="carte echange">
      <p className="echange-question">
        <span className="ref">Votre question</span>
        <br />
        {question}
      </p>
      {sourcee ? (
        <Message ton="succes" titre={`Réponse appuyée sur ${sources.length} source${sources.length > 1 ? 's' : ''}`}>
          {resultat.reponse}
        </Message>
      ) : resultat.trouve ? (
        <Message ton="attention" titre="Réponse non sourcée : à vérifier">
          {resultat.reponse}
        </Message>
      ) : (
        <Message ton="attention" titre="Information non trouvée">
          {resultat.reponse || "Le copilote n'a rien trouvé de fiable dans vos règles et documents."}
        </Message>
      )}
      {sources.length > 0 && (
        <>
          <h3>Sources</h3>
          <ListeSources sources={sources} />
        </>
      )}
    </article>
  )
}
