# 🧠 AI Data Prep Pipeline — Serverless (AWS)

## 🎯 Objectif du projet

Ce projet a été réalisé dans une logique d’apprentissage structuré autour du cloud et du développement backend.

L’objectif n’était pas uniquement de construire un pipeline fonctionnel, mais aussi de :

- Tester une **architecture hexagonale** dans un cas concret
- Expérimenter l’outil **Kiro (AWS)** découvert lors de l’AWS Summit Paris, afin de mieux comprendre les pratiques actuelles du marché
- Se rapprocher des **standards utilisés en entreprise**
- Continuer un apprentissage **autodidacte** en travaillant sur un projet réel
- Approfondir la compréhension :
  - des **patterns**
  - du **cloud AWS**
  - des **choix architecturaux**

👉 Les choix techniques et architecturaux ont été faits de manière autonome, dans une démarche d’apprentissage et d’expérimentation.

---

## 🏗️ Architecture globale

Pipeline serverless déclenché automatiquement :

S3 (input)  
→ EventBridge  
→ Step Functions  
→ Lambda (x4)  
→ S3 (output CSV)

---

## ⚙️ Stack technique

### Cloud

- Amazon S3 — stockage des fichiers input/output
- AWS Lambda — traitement serverless
- AWS Step Functions — orchestration du pipeline
- Amazon EventBridge — déclenchement automatique
- Amazon Bedrock — analyse via IA

### Infrastructure

- AWS CDK (Python)
- Docker (build des dépendances compatible Lambda)

### Backend

- Python 3.12
- Architecture hexagonale
- Patterns utilisés :
  - Adapter
  - Use case
  - séparation domain / application / infrastructure

---

## 🧩 Structure du projet

src/

- application → cas d’usage
- domain → logique métier
- infrastructure → intégration AWS / Bedrock
- shared → utilitaires

lambdas/

- load_and_validate
- preprocess
- analyze
- save_csv

infrastructure/

- CDK (déploiement infra)

---

## 🔄 Pipeline métier

### 1. Load & Validate

- Lecture du fichier depuis S3
- Validation (taille, type)
- Construction des metadata

### 2. Preprocess

- Nettoyage du texte
- Normalisation

### 3. Analyze (IA)

- Appel à Bedrock via Strands
- Extraction :
  - résumé
  - catégorie
  - mots-clés

### 4. Save CSV

- Transformation des données
- Écriture dans S3

---

## 🚀 Fonctionnement automatique

1. Un fichier est upload dans S3 (`input/`)
2. EventBridge détecte l’événement
3. Step Functions orchestre les étapes
4. Les Lambdas traitent les données
5. Le résultat est écrit dans `output/`

---

## 🧪 Exemple de flux de données

### 📥 Input (EventBridge → Step Functions)

{
"metadata": {
"bucket": "text-to-csv-pipeline-xxx",
"key": "input/test.txt",
"execution_id": "abc-123",
"event_time": "2026-04-07T10:00:00Z"
},
"content": {},
"features": {},
"analysis": {},
"output": {}
}

### ⚙️ Après traitement complet

{
"metadata": { ... },
"content": {
"cleaned_text": "This is a simple test document."
},
"features": {
"word_count": 7,
"char_count": 36
},
"analysis": {
"category": "other",
"priority": "low",
"needs_review": false,
"summary": "Simple test document",
"keywords": ["test", "document"]
},
"output": {
"s3_key": "output/test.csv"
}
}

---

## 🧱 Choix architecturaux

### Architecture hexagonale

Le projet est structuré selon une architecture hexagonale :

- **Domain** → logique métier indépendante
- **Application** → orchestration des cas d’usage
- **Infrastructure** → accès aux services externes

👉 Cela permet :

- un meilleur découplage
- une meilleure testabilité
- une évolution plus simple du projet

---

### Orchestration avec Step Functions

Step Functions a été utilisé pour :

- rendre le pipeline explicite
- gérer les erreurs et retries
- améliorer la lisibilité globale

👉 Chaque Lambda reste simple et dédiée à une seule responsabilité.

---

### Architecture événementielle

Le pipeline repose sur :

S3 → EventBridge → Step Functions

👉 Ce choix permet :

- un déclenchement automatique
- un système découplé
- une bonne scalabilité

---

### Intégration IA (Bedrock + Strands)

- utilisation d’un adapter pour isoler la dépendance
- parsing contrôlé des réponses
- gestion des erreurs

👉 Le modèle **Claude 3 Haiku** a été choisi pour :

- sa rapidité
- son coût
- son adéquation avec un besoin simple

---

## ⚖️ Trade-offs

### Simplicité vs validation stricte

- validation `.txt` faite dans la Lambda  
  → évite de complexifier la règle EventBridge

---

### Layer vs packaging direct

- utilisation d’un **Lambda Layer**  
  → centralisation des dépendances  
  → réduction de duplication

---

### Step Functions vs enchaînement direct

- Step Functions apporte :
  - visibilité
  - retry
  - traçabilité

---

## 🔍 Observabilité

- logs CloudWatch par Lambda
- suivi des exécutions Step Functions
- propagation des erreurs

👉 Permet de comprendre facilement le comportement du pipeline.

---

## ⚠️ Difficultés rencontrées

- gestion des dépendances Python en Lambda
- compatibilité ARM / x86
- configuration IAM (Bedrock)
- parsing des réponses IA
- orchestration Step Functions

---

## 🎯 Résultat

- pipeline serverless fonctionnel
- déclenchement automatique
- architecture structurée
- intégration IA opérationnelle

---

## 🚧 Améliorations possibles

- monitoring avancé
- alerting
- dashboard
- gestion multi-fichiers
- exposition via API
- interface utilisateur

---

## ✍️ Auteur

Projet réalisé dans le cadre d’un apprentissage autodidacte,  
avec l’objectif de monter en compétence sur le cloud et les architectures modernes.
