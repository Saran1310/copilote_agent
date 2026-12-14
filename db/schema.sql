-- =====================================================================
-- Ateliers Michel : schéma relationnel (données fictives, projet HETIC)
--
-- Compatible SQLite et PostgreSQL : SQL standard uniquement.
--   * Les identifiants sont attribués par le pipeline (pas d'auto-incrément,
--     dont la syntaxe diffère entre les deux moteurs) : rechargement reproductible.
--   * Montants en NUMERIC(12,2), taux en fraction (0.055 = 5,5 %).
--   * Dates au format ISO AAAA-MM-JJ (type DATE en PostgreSQL, texte en SQLite).
--   * Clés étrangères : activées côté connexion en SQLite (PRAGMA dans le code
--     Python, pas ici).
--   * Chaque valeur normalisée est accompagnée de sa valeur brute (*_source).
-- =====================================================================


-- ---------------------------------------------------------------------
-- Référentiel
-- ---------------------------------------------------------------------

-- Fournisseurs canoniques : ceux du référentiel (onglet Grille_Tarifs_Fournisseurs
-- et Accords_Fournisseurs).
CREATE TABLE fournisseurs (
    fournisseur_id  INTEGER      PRIMARY KEY,
    nom             TEXT         NOT NULL UNIQUE
);

-- Noms de fournisseurs rencontrés ailleurs (compta, tarifs perso) et non reconnus.
-- fournisseur_id est NULL tant que le rattachement n'a pas été fait à la main.
CREATE TABLE fournisseur_alias (
    alias           TEXT         PRIMARY KEY,         -- tel que lu : 'KPRO', 'kpro', 'Leroy'
    fournisseur_id  INTEGER      REFERENCES fournisseurs (fournisseur_id),
    vu_dans         TEXT         NOT NULL             -- 'compta', 'tarifs_perso', ou les deux
);

CREATE TABLE produits (
    produit_id              INTEGER        PRIMARY KEY,
    ref                     TEXT           NOT NULL UNIQUE,
    origine                 TEXT           NOT NULL
                            CHECK (origine IN ('referentiel', 'tarifs_perso')),
    designation             TEXT           NOT NULL,
    categorie               TEXT,
    fournisseur_id          INTEGER        REFERENCES fournisseurs (fournisseur_id),
    fournisseur_source      TEXT,
    dimensions              TEXT,
    prix_achat_ht           NUMERIC(12,2),
    prix_achat_ht_source    TEXT,
    coef_marge              NUMERIC(6,3),
    coef_marge_source       TEXT,
    prix_vente_ht           NUMERIC(12,2),
    prix_vente_ht_source    TEXT,             -- ex. '1 470,00 €', '~2150', '2380€'
    temps_pose_h            NUMERIC(5,2),
    temps_pose_h_source     TEXT,
    taux_horaire_ht         NUMERIC(8,2),
    taux_horaire_ht_source  TEXT,
    uw                      NUMERIC(4,2),     -- NULL pour l'agencement
    uw_source               TEXT,
    maj_tarif_source        TEXT,             -- tarifs perso : 'mars', '?', '01/2026'
    source_catalogue        TEXT
);

CREATE TABLE regles (
    code_regle                   TEXT          PRIMARY KEY,
    categorie                    TEXT          NOT NULL,
    condition_declenchement      TEXT,
    seuil_technique              TEXT,
    taux_tva                     NUMERIC(5,4),
    taux_tva_source              TEXT,
    taux_majoration_pose         NUMERIC(5,4),
    taux_majoration_pose_source  TEXT,
    mention_obligatoire          TEXT,
    source_reglementaire         TEXT
);

CREATE TABLE accords (
    accord_id             INTEGER        PRIMARY KEY,
    fournisseur_id        INTEGER        NOT NULL REFERENCES fournisseurs (fournisseur_id),
    actif                 BOOLEAN        NOT NULL,
    actif_source          TEXT,
    taux_remise           NUMERIC(5,4),
    taux_remise_source    TEXT,
    date_fin              DATE,
    date_fin_source       TEXT,
    note                  TEXT
);


-- ---------------------------------------------------------------------
-- Activité
-- ---------------------------------------------------------------------

CREATE TABLE clients (
    client_id    INTEGER   PRIMARY KEY,
    nom          TEXT      NOT NULL UNIQUE,      -- casse normalisée : 'Mme Pasquier'
    type_client  TEXT
                 CHECK (type_client IN ('particulier', 'copropriete', 'collectivite', 'sci'))
);

-- Aucune adresse dans les sources : un chantier = un client dans une ville.
CREATE TABLE chantiers (
    chantier_id  INTEGER   PRIMARY KEY,
    client_id    INTEGER   NOT NULL REFERENCES clients (client_id),
    ville        TEXT      NOT NULL,
    UNIQUE (client_id, ville)
);

CREATE TABLE devis (
    devis_id          INTEGER        PRIMARY KEY,
    ligne_source      INTEGER        NOT NULL,   -- n° de ligne Excel
    numero            TEXT           NOT NULL,   -- 'D2026-007' (non unique : doublons conservés)
    numero_source     TEXT           NOT NULL,   -- '2026/7'
    date_devis        DATE,
    date_source       TEXT,                      -- '11/10', '17-10-26', '2026-11-28 00:00:00'
    client_id         INTEGER        REFERENCES clients (client_id),
    client_source     TEXT,
    chantier_id       INTEGER        REFERENCES chantiers (chantier_id),
    ville_source      TEXT,
    objet_source      TEXT,
    montant_ht        NUMERIC(12,2),
    montant_source    TEXT,                      -- '8 330€'
    taux_tva          NUMERIC(5,4),              -- NULL si '?' ou vide
    mention_rge       BOOLEAN,                   -- NULL si TVA inconnue
    tva_source        TEXT,                      -- '5,5 RGE', '10%', '?'
    statut            TEXT           NOT NULL
                      CHECK (statut IN ('envoye', 'en_attente', 'signe', 'perdu',
                                        'a_refaire', 'inconnu')),
    statut_source     TEXT,                      -- 'SIGNE', 'relancé 2x', 'ok'
    nb_relances       INTEGER        CHECK (nb_relances >= 0),
    relance_source    TEXT,                      -- 'x', 'oui', '2'
    remarque          TEXT,
    doublon_de        INTEGER        REFERENCES devis (devis_id)  -- NULL = ligne de référence
);

-- Colonne « objet » éclatée : un ouvrage par élément de la liste (sans quantité).
CREATE TABLE devis_ouvrages (
    devis_id        INTEGER   NOT NULL REFERENCES devis (devis_id),
    position        INTEGER   NOT NULL,          -- rang dans la liste « objet »
    ouvrage_source  TEXT      NOT NULL,          -- 'Fenêtre PVC 2 vantaux'
    produit_id      INTEGER   REFERENCES produits (produit_id),
    PRIMARY KEY (devis_id, position)
);

CREATE TABLE poseurs (
    poseur_id  INTEGER  PRIMARY KEY,
    nom        TEXT     NOT NULL UNIQUE          -- 'Bruno', 'Kevin', 'Théo', 'intérim'
);

CREATE TABLE poses (
    pose_id                INTEGER        PRIMARY KEY,
    ligne_source           INTEGER        NOT NULL,
    semaine_iso            INTEGER        NOT NULL CHECK (semaine_iso BETWEEN 1 AND 53),
    semaine_source         TEXT           NOT NULL,   -- 'S12'
    jour_semaine           INTEGER        CHECK (jour_semaine BETWEEN 1 AND 7),
    jour_source            TEXT,                      -- 'mar', 'Mardi', 'lundi'
    date_pose              DATE,                      -- reconstruite : 2026 + semaine + jour
    equipe_source          TEXT,                      -- 'Kevin + Théo'
    client_id              INTEGER        REFERENCES clients (client_id),
    client_source          TEXT,
    chantier_id            INTEGER        REFERENCES chantiers (chantier_id),
    ville_source           TEXT,                      -- colonne « adresse » du planning
    produit_id             INTEGER        REFERENCES produits (produit_id),
    ouvrage_source         TEXT,
    heures_prevues         NUMERIC(5,2),
    heures_prevues_source  TEXT,
    heures_reelles         NUMERIC(5,2),              -- NULL si non saisi
    heures_reelles_source  TEXT,
    note                   TEXT
);

CREATE TABLE pose_poseurs (
    pose_id    INTEGER  NOT NULL REFERENCES poses (pose_id),
    poseur_id  INTEGER  NOT NULL REFERENCES poseurs (poseur_id),
    PRIMARY KEY (pose_id, poseur_id)
);

CREATE TABLE ecritures_compta (
    ecriture_id         INTEGER        PRIMARY KEY,
    ligne_source        INTEGER        NOT NULL,
    journal             TEXT           NOT NULL CHECK (journal IN ('VE', 'AC', 'BQ')),
    date_ecriture       DATE           NOT NULL,
    date_source         TEXT           NOT NULL,   -- '20261022'
    compte_num          TEXT           NOT NULL,
    compte_lib          TEXT,
    piece_ref           TEXT           NOT NULL UNIQUE,
    libelle             TEXT,                      -- EcritureLib brut
    debit               NUMERIC(12,2),             -- valeurs telles quelles, sens non corrigé
    debit_source        TEXT,                      -- '3503,91'
    credit              NUMERIC(12,2),
    credit_source       TEXT,
    est_avoir           BOOLEAN        NOT NULL DEFAULT FALSE,
    client_id           INTEGER        REFERENCES clients (client_id),         -- via 'Fact <client>'
    fournisseur_alias   TEXT           REFERENCES fournisseur_alias (alias)    -- 'KPRO', 'Leroy'
);


-- ---------------------------------------------------------------------
-- Qualité des données
-- ---------------------------------------------------------------------

-- Une ligne par correction, doublon ou cas ambigu ; sert à générer rapport_qualite.md.
CREATE TABLE anomalies (
    anomalie_id     INTEGER  PRIMARY KEY,
    source          TEXT     NOT NULL
                    CHECK (source IN ('devis', 'poses', 'compta', 'referentiel', 'tarifs_perso')),
    ligne_source    INTEGER,
    champ           TEXT,
    valeur_brute    TEXT,
    valeur_retenue  TEXT,
    type_anomalie   TEXT     NOT NULL
                    CHECK (type_anomalie IN ('correction', 'doublon', 'valeur_manquante',
                                             'ambigu', 'incoherence')),
    description     TEXT     NOT NULL,
    a_trancher      BOOLEAN  NOT NULL DEFAULT FALSE
);


-- ---------------------------------------------------------------------
-- Vues
-- ---------------------------------------------------------------------

-- Devis sans les doublons (à utiliser par défaut dans le tableau de bord).
CREATE VIEW v_devis AS
SELECT *
FROM devis
WHERE doublon_de IS NULL;
