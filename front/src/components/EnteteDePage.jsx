export default function EnteteDePage({ titre, children }) {
  return (
    <div className="entete-page">
      <h1>{titre}</h1>
      {children && <p className="sous-titre">{children}</p>}
    </div>
  )
}
