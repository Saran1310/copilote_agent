-- =====================================================================
-- Ateliers Michel : modèle SQL (contrat du groupe, section 2, porteur P1)
--
-- Base cible : PostgreSQL. SQLite accepté en local : le pipeline remplace
-- seulement « SERIAL PRIMARY KEY » par « INTEGER PRIMARY KEY » (même effet :
-- identifiant attribué automatiquement).
--
-- Conventions :
--   * ids métier en texte : CLI-001, CHA-001, D2026-001 ;
--   * taux en pourcentage : 5.5, 10, 20 (NUMERIC(4,2)) ;
--   * montants en NUMERIC(10,2), dates en DATE (format ISO AAAA-MM-JJ) ;
--   * toute colonne nettoyée garde sa valeur brute dans <colonne>_source (TEXT).
--
-- Produits, fournisseurs, règles et accords vivent dans le graphe (section 1) :
-- le pipeline les fournit en CSV dans data/clean/graphe/, pas dans cette base.
-- =====================================================================


CREATE TABLE clients (
    id           TEXT PRIMARY KEY,                -- CLI-001
    nom          TEXT NOT NULL UNIQUE,            -- 'Mme Pasquier'
    nom_source   TEXT,                            -- variantes lues, séparées par ' | '
    type         TEXT CHECK (type IN ('particulier', 'copropriete', 'sci', 'collectivite')),
    ville        TEXT,
    adresse      TEXT,                            -- absents des données
    code_postal  TEXT,
    telephone    TEXT,
    email        TEXT
);

CREATE TABLE chantiers (
    id                    TEXT PRIMARY KEY,       -- CHA-001
    client_id             TEXT NOT NULL REFERENCES clients (id),
    ville                 TEXT,
    type_logement         TEXT CHECK (type_logement IN ('maison', 'appartement', 'immeuble', 'local_commercial')),
    annee_construction    INTEGER,
    logement_plus_2_ans   BOOLEAN,
    depose_totale         BOOLEAN,                -- règle MAJ-CHNT-DEPOSE-07
    etage_sans_ascenseur  BOOLEAN,                -- règle MAJ-CHNT-ACCES-08
    hyper_centre_abf      BOOLEAN,                -- règle MAJ-CHNT-CENTRE-09
    notes_brutes          TEXT,
    date_visite           DATE
);

CREATE TABLE devis (
    id                     TEXT PRIMARY KEY,      -- D2026-001
    numero_origine         TEXT NOT NULL,         -- tel qu'écrit par Bruno : 'D2', '2026/7'
    chantier_id            TEXT REFERENCES chantiers (id),
    client_source          TEXT,                  -- nom du client tel qu'écrit sur la ligne
    statut                 TEXT NOT NULL
                           CHECK (statut IN ('brouillon', 'a_valider', 'envoye', 'signe', 'refuse', 'inconnu')),
    statut_source          TEXT,
    date_creation          DATE,
    date_creation_source   TEXT,
    date_envoi             DATE,
    date_reponse           DATE,
    nb_relances            INTEGER,
    nb_relances_source     TEXT,
    taux_tva               NUMERIC(4,2),          -- 5.5, 10, 20 ; NULL si inconnu
    taux_tva_source        TEXT,
    total_ht               NUMERIC(10,2),         -- montant du suivi, pris comme HT hors pose
    total_ht_source        TEXT,
    total_tva              NUMERIC(10,2),         -- calculés par le code
    total_ttc              NUMERIC(10,2),
    remarque               TEXT,
    genere_par_ia          BOOLEAN NOT NULL DEFAULT FALSE,
    valide_par             TEXT,
    duree_preparation_min  INTEGER
);

CREATE TABLE lignes_devis (
    id                       SERIAL PRIMARY KEY,
    devis_id                 TEXT NOT NULL REFERENCES devis (id),
    type_ligne               TEXT NOT NULL CHECK (type_ligne IN ('produit', 'pose')),
    produit_ref              TEXT,                -- = Produit.ref du graphe ; NULL pour la pose
    designation              TEXT NOT NULL,
    quantite                 NUMERIC(10,3),       -- 3 décimales : heures de pose 4,5 h x 1,25 = 5,625 h
    quantite_source          TEXT,
    unite                    TEXT CHECK (unite IN ('u', 'h')),
    prix_unitaire_ht         NUMERIC(10,2),
    prix_unitaire_ht_source  TEXT,
    remise_pct               NUMERIC(5,2) NOT NULL DEFAULT 0,
    accord_id                TEXT,                -- = Accord.id du graphe
    taux_tva                 NUMERIC(4,2),        -- pas de CHECK : les PDF ont des TVA incohérentes, signalées
    taux_tva_source          TEXT,
    total_ht                 NUMERIC(10,2),
    total_ht_source          TEXT
);

CREATE TABLE produits_alias (
    alias                 TEXT PRIMARY KEY,       -- 'FEN-PVC-2V', 'FENPVC2V', 'Fenêtre PVC 2 vantaux'
    source                TEXT NOT NULL CHECK (source IN ('tarifs_perso', 'facture', 'suivi', 'devis_pdf')),
    produit_ref           TEXT NOT NULL,          -- = Produit.ref du graphe (réf de Bruno)
    prix_achat_ht         NUMERIC(10,2),
    prix_vente_ht         NUMERIC(10,2),
    prix_vente_ht_source  TEXT                    -- '~2150', '2380€'
);

CREATE TABLE poses (
    id                     SERIAL PRIMARY KEY,
    semaine                INTEGER,               -- 'S2' -> 2
    semaine_source         TEXT,
    jour                   TEXT CHECK (jour IN ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')),
    jour_source            TEXT,
    equipe                 TEXT,                  -- 'Kevin + Théo', 'intérim'
    client_id              TEXT REFERENCES clients (id),
    client_source          TEXT,
    ville                  TEXT,                  -- colonne « adresse » du planning
    ouvrage                TEXT,                  -- à relier par produits_alias
    heures_prevues         NUMERIC(5,2),
    heures_reelles         NUMERIC(5,2),
    note                   TEXT
);

CREATE TABLE factures (
    id                   TEXT PRIMARY KEY,        -- n° lu sur la facture ; = ecritures_compta.piece_ref
    fournisseur          TEXT,                    -- tel que lu
    date_facture         DATE,
    date_facture_source  TEXT,
    montant_ht           NUMERIC(10,2),
    montant_ht_source    TEXT,
    montant_tva          NUMERIC(10,2),
    montant_tva_source   TEXT,
    montant_ttc          NUMERIC(10,2),
    montant_ttc_source   TEXT,
    taux_tva             NUMERIC(4,2),
    taux_tva_source      TEXT,
    fichier_source       TEXT NOT NULL,           -- nom du JPG
    confiance_ocr        NUMERIC(3,2) CHECK (confiance_ocr BETWEEN 0 AND 1)
);

CREATE TABLE lignes_facture (
    id                       SERIAL PRIMARY KEY,
    facture_id               TEXT NOT NULL REFERENCES factures (id),
    ref_fournisseur          TEXT,                -- telle que lue : 'FENPVC2V'
    designation              TEXT,
    quantite                 NUMERIC(10,2),
    quantite_source          TEXT,
    prix_unitaire_ht         NUMERIC(10,2),
    prix_unitaire_ht_source  TEXT
);

CREATE TABLE ecritures_compta (
    id                    SERIAL PRIMARY KEY,
    journal               TEXT NOT NULL CHECK (journal IN ('VE', 'AC', 'BQ')),
    date_ecriture         DATE,
    date_ecriture_source  TEXT,
    compte                TEXT NOT NULL,
    compte_lib            TEXT,
    piece_ref             TEXT NOT NULL,
    libelle               TEXT,
    debit                 NUMERIC(10,2),          -- tels quels : aucun sens inversé
    debit_source          TEXT,
    credit                NUMERIC(10,2),
    credit_source         TEXT,
    devis_id              TEXT REFERENCES devis (id)  -- rapprochement client + montant, sinon NULL
);

CREATE TABLE anomalies (
    id              SERIAL PRIMARY KEY,
    fichier_source  TEXT NOT NULL,                -- 'SUIVI DEVIS 2026 v3 FINAL (2).xlsx'
    ligne_source    INTEGER,
    table_cible     TEXT,                         -- 'devis'
    id_cible        TEXT,                         -- 'D2026-034'
    champ           TEXT,                         -- 'taux_tva'
    valeur_brute    TEXT,
    probleme        TEXT NOT NULL,                -- 'TVA inconnue (?)', 'doublon', 'date sans année'
    action          TEXT NOT NULL CHECK (action IN ('ignoree', 'corrigee', 'a_verifier'))
);

-- =====================================================================
-- Vues du tableau de bord (contrat : GET /api/tableau-de-bord et /api/alertes)
--
-- Écrites pour PostgreSQL. Pour SQLite, le pipeline remplace seulement
-- les deux expressions de date de v_devis_sans_reponse (voir run_all.TRADUCTIONS_SQLITE) :
-- même calcul en heure locale de la machine, avec date(), julianday() et le modificateur localtime.
-- =====================================================================

-- Une ligne : effectifs par statut et indicateurs.
--   taux_signature = signés / (signés + refusés), hors devis en attente ;
--                    NULL s'il n'y a encore ni signé ni refusé.
--   ca_prevu_ht    = somme des total_ht des devis « envoye », non pondérée.
--   Les devis sans total_ht ne comptent pas dans les sommes (SUM ignore NULL).
CREATE VIEW v_tableau_de_bord AS
SELECT
    COUNT(*)                                                  AS nb_devis,
    SUM(CASE WHEN statut = 'brouillon' THEN 1 ELSE 0 END)     AS nb_brouillon,
    SUM(CASE WHEN statut = 'a_valider' THEN 1 ELSE 0 END)     AS nb_a_valider,
    SUM(CASE WHEN statut = 'envoye'    THEN 1 ELSE 0 END)     AS nb_envoye,
    SUM(CASE WHEN statut = 'signe'     THEN 1 ELSE 0 END)     AS nb_signe,
    SUM(CASE WHEN statut = 'refuse'    THEN 1 ELSE 0 END)     AS nb_refuse,
    SUM(CASE WHEN statut = 'inconnu'   THEN 1 ELSE 0 END)     AS nb_inconnu,
    1.0 * SUM(CASE WHEN statut = 'signe' THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN statut IN ('signe', 'refuse') THEN 1 ELSE 0 END), 0)
                                                              AS taux_signature,
    COALESCE(SUM(CASE WHEN statut = 'signe'  THEN total_ht END), 0) AS ca_signe_ht,
    COALESCE(SUM(CASE WHEN statut = 'envoye' THEN total_ht END), 0) AS ca_prevu_ht
FROM devis;

-- Devis envoyés sans réponse depuis au moins 15 jours (alerte « devis_sans_reponse »).
-- La date de référence est le jour de la requête, à l'heure de Paris (et non en UTC :
-- entre minuit et 1 h ou 2 h, la date UTC est encore celle de la veille).
CREATE VIEW v_devis_sans_reponse AS
SELECT
    d.id,
    d.numero_origine,
    c.nom                        AS client,
    d.date_envoi,
    ((now() AT TIME ZONE 'Europe/Paris')::date - d.date_envoi) AS jours_sans_reponse,
    d.nb_relances,
    d.total_ht
FROM devis d
LEFT JOIN chantiers ch ON ch.id = d.chantier_id
LEFT JOIN clients c    ON c.id = ch.client_id
WHERE d.statut = 'envoye'
  AND d.date_reponse IS NULL
  AND d.date_envoi <= (now() AT TIME ZONE 'Europe/Paris')::date - INTERVAL '15 days';
