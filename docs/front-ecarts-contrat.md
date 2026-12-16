# Écarts entre le front et le contrat d'API

Le cahier des charges du front demande des informations que le contrat (§4) ne donne pas.
Rien n'a été inventé : voici ce que fait le front aujourd'hui et ce qu'il faudrait trancher avec Iris (P4).

| # | Besoin du cahier des charges | Ce que dit le contrat | Ce que fait le front | À décider |
|---|---|---|---|---|
| 1 | Valider un pré-devis sans le confondre avec son envoi au client | `POST /devis/{id}/validation` passe le devis à `envoye` : valider = envoyer | Bouton « Valider le devis » ; la confirmation précise que l'appli n'envoie rien au client et que le devis apparaîtra « Envoyé » dans le suivi | Ajouter un statut `valide` (validé, pas encore transmis) et une action d'envoi séparée ? |
| 2 | Statut « Accepté » | Le contrat dit `signe` | Affiché « Signé », comme dans le contrat | Rien |
| 3 | Statut des devis au statut vide du suivi | `inconnu` (22 devis dans les vraies données) | Affiché « Statut non renseigné » | Rien |
| 4 | Nombre de devis « en cours » | Pas défini | Pas de total inventé : 3 cartes séparées « À valider » (`a_valider`), « En attente de réponse » (`envoye`), « Signés » (`signe`) | Définir « en cours » si on veut un seul chiffre |
| 5 | Nombre d'alertes importantes | Pas dans `GET /tableau-de-bord` | Compte des alertes `urgent` + `attention` de `GET /api/alertes` | Ajouter `nb_alertes` au tableau de bord ? |
| 6 | Liste des devis par statut | Réglé : le format de `GET /api/devis` est au §4 (même format que `derniers_devis`) | Utilise ce format | Rien |
| 7 | Questions : distinguer confirmé / incertain / non disponible | Seulement `reponse`, `sources`, `trouve` | Vert « Réponse appuyée sur N sources » si `trouve` et sources ; orange « Information non trouvée » sinon ; orange « non sourcée » si `trouve` sans source | Ajouter un champ `incertitudes` (liste) à la réponse ? |
| 8 | Alertes « devis sans réponse » : date d'envoi | Réglé : l'alerte porte `date_envoi` (§4) | Affiche la date d'envoi et le nombre de jours écoulés ; plus d'appel à `GET /api/devis` | Rien |
| 9 | Actions sur les alertes (relancer, renouveler) | Aucune route d'action | Texte « Action conseillée » + lien « Voir le devis » ; aucune action envoyée | Routes d'action plus tard (bonus) |
| 10 | Détail d'un devis | Réglé : `GET /api/devis/{id}` lit la vraie base | Les devis du suivi s'affichent sans lignes (« Aucune prestation chiffrée ») ; un id inconnu affiche « Le devis … n'existe pas » | Rien |
| 11 | Pré-devis : sources des prix | `regles_appliquees` (id, libellé, texte source) et `accord_id` par ligne | Affichés dans « Sources utilisées » et sous chaque ligne | Rien |
| 12 | Brief du matin | `GET /api/brief` (bonus) | Page « Brief du jour » : texte, devis à valider, alertes | Rien |
| 13 | Corriger la quantité de deux lignes du même produit (ex. deux tailles de fenêtre PVC) | Réglé : chaque ligne a un `id`, et une correction désigne la ligne par cet `id` (§4) | Envoie `{ id, quantite }` ; `produit_ref` seulement si l'API n'a pas donné d'`id` | Rien |
| 14 | Mesurer le gain : temps de relecture de Bruno (§7) | Réglé : `duree_validation_ms` en validation (§4) | Chronomètre la relecture (ouverture du devis → décision), l'affiche et l'envoie à l'API | Rien |
