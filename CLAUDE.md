# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Architecture

Ce projet est un **connecteur Gmail multi-comptes** conçu comme un skill pour Claude Code. Il repose sur deux scripts Python indépendants :

- **`scripts/setup_account.py`** — Authentification OAuth 2.0, à exécuter une fois par compte. Lance un serveur HTTP local pour capturer le code de redirection, avec fallback en saisie manuelle.
- **`scripts/gmail_client.py`** — Client Gmail principal. Toutes les opérations (liste, lecture, envoi, réponse, labels, corbeille) passent par ce script via des sous-commandes.

### Stockage des tokens (dual-store)

Les tokens OAuth sont maintenus à deux endroits pour survivre aux sessions :
- **Persistant** : `~/.claude/gmail-accounts/tokens/{name}.json` (source de vérité)
- **Session** : `outputs/.gmail-accounts/tokens/{name}.json` (répertoire de travail courant)

`gmail_client.py` recharge et resynchronise automatiquement les tokens expirés vers le store persistant via la variable d'environnement `GMAIL_PERSIST_DIR`.

### Comptes nommés

Les comptes sont identifiés par un nom court (ex. `pro`, `perso`) et non par l'adresse email. L'argument `--account` accepte un nom unique, une liste (`pro,perso`) ou `all`.

## Commandes

### Bootstrap (à faire une fois par session)

```bash
pip install --break-system-packages -q google-auth google-auth-oauthlib \
  google-api-python-client requests requests-oauthlib
```

### Ajouter un compte

```bash
python3 scripts/setup_account.py \
  --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ \
  --name pro \
  --persist-dir ~/.claude/gmail-accounts
```

### Opérations Gmail

```bash
# Lister les comptes connectés
python3 scripts/gmail_client.py --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ list-accounts

# Lister les emails non lus d'un compte
python3 scripts/gmail_client.py --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ \
  --account pro list-messages --query "is:unread" --max 10

# Lire un email
python3 scripts/gmail_client.py --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ \
  --account pro get-message --id <message-id>

# Envoyer un email
python3 scripts/gmail_client.py --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ \
  --account pro send --to "dest@example.com" --subject "Sujet" --body "Corps"

# Répondre (préserve le threading Gmail)
python3 scripts/gmail_client.py --credentials credentials.json \
  --tokens-dir outputs/.gmail-accounts/tokens/ \
  --account pro reply --id <message-id> --body "Réponse"
```

## Fichiers sensibles

`credentials.json` (OAuth client ID Google) et `tokens/*.json` ne doivent jamais être commités — ils sont exclus par `.gitignore`. Les tokens sont créés avec les permissions `0o600`, le répertoire persistant avec `0o700`.

## Prérequis

- Python 3.10+
- Un projet Google Cloud avec l'API Gmail activée et des credentials OAuth 2.0 de type "Desktop app" (`credentials.json`)
- Voir `SKILL.md` pour le guide complet de configuration Google Cloud Console
