# WatchMyBusiness — tableau de bord Watchy

Front React (Vite + Tailwind) branché sur l’API Cloud Run / BigQuery.

- **Notre modèle** : analyses NLP maison (`analyses_maison` / version `fallafel-v3+fallafel-v4`)
- **Gemini** : analyses de référence (`avis_analyses` version `v1`)
- **Watchy** : assistant à règles (pas d’appel LLM) à partir des chiffres de la semaine

## En ligne

https://wmb-web-dvkcxrfe6q-ew.a.run.app  
Bascule « Notre modèle / Gemini » dans la barre du haut.

## Développement local

```powershell
cd frontend
npm install
npm run dev        # http://localhost:3000 — proxy /api → Cloud Run
```

Variable optionnelle : `VITE_API_BASE=https://wmb-web-dvkcxrfe6q-ew.a.run.app`

## Build pour Cloud Run

```powershell
cd frontend
npm run build      # écrit dans app/watchmybusiness/static/
..\deployer.ps1
```
