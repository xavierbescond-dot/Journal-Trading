# 📈 Tradeviz — Journal de trading (Swing Trading)

Application web **100 % locale** de journal de trading pour le swing trading.
Python + Streamlit + Plotly + SQLite. Aucune donnée ne quitte ton ordinateur.

## Fonctionnalités

- **Capital & paramètres** (barre latérale) : capital initial, risque max par trade en %,
  capital actuel recalculé dynamiquement selon les trades clôturés, filtres globaux
  par stratégie / actif / période appliqués à tous les graphiques et statistiques.
- **Saisie & calculateur** : calculateur de taille de position en temps réel avec
  risque initial en € et en % du capital, alerte rouge si le seuil est dépassé,
  bouton pour reporter les valeurs dans le formulaire. Champs : dates d'entrée/sortie,
  actif, sens (Long/Short), stratégie personnalisable, prix d'entrée, SL, TP, prix de
  sortie réel, taille, frais, psychologie Edgewonk (état émotionnel, respect du plan,
  respect du SL, notes, lien vers une capture TradingView). Modification de trade existante.
- **Moteur de calcul automatique** : P&L net (€), risque initial (€), R-multiple réalisé,
  statut (Gagné / Perdu / Break-Even / En cours).
- **Tableau de bord** : cartes KPI (P&L total € et %, winrate, R moyen, profit factor,
  expectancy € et R, drawdown max), courbe d'équité, performance par stratégie,
  audit psychologique (P&L moyen et winrate par état émotionnel, coût en € des erreurs
  de discipline).
- **Journal** : tableau coloré (vert/rouge), clôture de trade en cours, suppression
  sécurisée, export CSV complet et import CSV.
- Thème sombre, gestion propre des divisions par zéro.

## Installation & lancement

Prérequis : **Python 3.10 ou plus récent**.

```bash
# 1. Télécharge/récupère le projet puis place-toi dans le dossier
cd tradeviz

# 2. Crée un environnement virtuel (recommandé)
python3 -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate

# 3. Installe les dépendances
pip install -r requirements.txt

# 4. Lance l'application
streamlit run app.py
```

Le navigateur s'ouvre automatiquement sur **http://localhost:8501**.
La base SQLite (`tradeviz.db`) est créée automatiquement dans le dossier du projet.

## Tests

```bash
pip install streamlit  # si pas déjà fait
python -m unittest discover -s tests -p "test_*.py" -v
```

Couvre le moteur de calcul (P&L, R, KPIs, drawdown, filtres), le stockage SQLite,
l'import/export CSV et l'UI complète via le framework AppTest de Streamlit.

## Structure

```
tradeviz/
├── app.py                 # Interface Streamlit (3 onglets + barre latérale)
├── tradeviz/
│   ├── engine.py          # Moteur de calcul financier (fonctions pures)
│   └── storage.py         # Persistance SQLite + import/export CSV
├── tests/
│   ├── test_engine.py     # Tests unitaires du moteur
│   ├── test_storage.py    # Tests du stockage et du CSV
│   └── test_app_smoke.py  # Tests de l'UI (AppTest)
├── requirements.txt
└── README.md
```

## Notes

- Variable d'environnement optionnelle `TRADEVIZ_DB_PATH` pour changer l'emplacement
  de la base de données.
- Export CSV : bouton dans l'onglet Journal. L'import attend le format produit par
  l'export (colonnes `id, entry_date, exit_date, asset, ...`).
