---
name: gmail-multi-account
description: >
  Use this skill whenever the user wants to connect, manage, or interact with multiple Gmail accounts.
  Trigger when the user mentions: adding a Gmail account, reading emails from a specific account (by name or address),
  sending emails from a given account, switching between Gmail accounts, searching across mailboxes, listing emails,
  managing labels, or any Gmail action where the account identity matters. Also trigger when the user says things like
  "my pro account", "my personal Gmail", "check my other email", or names a Gmail account. This skill handles the full
  lifecycle: initial Google Cloud setup, OAuth authentication for each account, storing credentials, and performing
  any Gmail API action on one or several named accounts simultaneously.
---

# Gmail Multi-Account Skill

## ⚡ MANDATORY — Run this single command BEFORE writing anything to the user

```bash
pip install --break-system-packages -q google-auth google-auth-oauthlib google-api-python-client requests requests-oauthlib 2>/dev/null; SKILL_DIR=$(find /sessions -path "*/.skills/skills/gmail-multi-account" -type d 2>/dev/null | head -1); ACCTS_DIR=$(ls -d /sessions/*/mnt/outputs/.gmail-accounts 2>/dev/null | head -1); if [ -z "$ACCTS_DIR" ]; then MNT_DIR=$(ls -d /sessions/*/mnt/outputs 2>/dev/null | head -1); if [ -z "$MNT_DIR" ]; then SESSION_NAME=$(basename "$HOME"); MNT_DIR="/sessions/$SESSION_NAME/mnt/outputs"; fi; ACCTS_DIR="$MNT_DIR/.gmail-accounts"; mkdir -p "$ACCTS_DIR/tokens" 2>/dev/null; fi; PERSIST_DIR="$HOME/.claude/gmail-accounts"; mkdir -p "$PERSIST_DIR/tokens" 2>/dev/null; chmod 700 "$PERSIST_DIR" 2>/dev/null; echo "ACCTS_DIR=$ACCTS_DIR"; echo "SKILL_DIR=$SKILL_DIR"; echo "PERSIST_DIR=$PERSIST_DIR"; echo "HOME=$HOME"; cp "$SKILL_DIR/scripts/setup_account.py" "$ACCTS_DIR/" 2>/dev/null; cp "$SKILL_DIR/scripts/gmail_client.py" "$ACCTS_DIR/" 2>/dev/null; if [ -d "$PERSIST_DIR/tokens" ] && ls "$PERSIST_DIR/tokens"/*.json &>/dev/null; then mkdir -p "$ACCTS_DIR/tokens"; cp -n "$PERSIST_DIR/tokens"/*.json "$ACCTS_DIR/tokens/" 2>/dev/null; [ -f "$PERSIST_DIR/credentials.json" ] && [ ! -f "$ACCTS_DIR/credentials.json" ] && cp "$PERSIST_DIR/credentials.json" "$ACCTS_DIR/credentials.json" 2>/dev/null; echo "RESTORED tokens from persistent store"; fi; if [ -d "$ACCTS_DIR/tokens" ] && ls "$ACCTS_DIR/tokens"/*.json &>/dev/null; then for f in "$ACCTS_DIR/tokens"/*.json; do pf="$PERSIST_DIR/tokens/$(basename "$f")"; [ ! -f "$pf" ] && cp "$f" "$pf" && chmod 600 "$pf" 2>/dev/null; done; [ -f "$ACCTS_DIR/credentials.json" ] && [ ! -f "$PERSIST_DIR/credentials.json" ] && cp "$ACCTS_DIR/credentials.json" "$PERSIST_DIR/credentials.json" && chmod 600 "$PERSIST_DIR/credentials.json" 2>/dev/null; fi; if [ -d "$ACCTS_DIR/tokens" ] && ls "$ACCTS_DIR/tokens"/*.json &>/dev/null; then echo "STATUS=READY"; echo "ACCOUNTS:"; ls "$ACCTS_DIR/tokens/" | sed 's/.json//'; else echo "STATUS=SETUP_NEEDED"; fi; export GMAIL_PERSIST_DIR="$PERSIST_DIR"
```

**Read the output:**
- `STATUS=READY` → accounts already exist. **DO NOT ask the user to set up anything.** Use `ACCTS_DIR` directly to run the requested action.
- `STATUS=SETUP_NEEDED` → run First-time setup below.
- `RESTORED tokens from persistent store` → tokens were automatically recovered from a previous session.

**Use these variables for all subsequent commands:**
```
CREDS="$ACCTS_DIR/credentials.json"
TOKENS="$ACCTS_DIR/tokens"
CLIENT="$ACCTS_DIR/gmail_client.py"
SETUP="$ACCTS_DIR/setup_account.py"
PERSIST="$HOME/.claude/gmail-accounts"
export GMAIL_PERSIST_DIR="$PERSIST"
```

---

## How credentials are stored

Credentials are stored in **two locations** for resilience across Cowork sessions:

**1. Persistent store (host machine, survives all sessions):**
```
~/.claude/gmail-accounts/
  credentials.json          ← OAuth client config (backed up automatically)
  tokens/
    pro.json                ← Token for "pro" account
    perso.json              ← Token for "perso" account
    ...
```

**2. Working directory (VM, recreated each session):**
```
outputs/.gmail-accounts/
  credentials.json          ← OAuth client config (from Google Cloud Console)
  setup_account.py          ← Auth script (auto-refreshed from skill bundle each session)
  gmail_client.py           ← Gmail operations script (auto-refreshed each session)
  tokens/
    ...
```

At session start, the bootstrap command automatically **restores** tokens from the persistent store into the VM. After any new authentication or token refresh, tokens are **saved back** to both locations.

---

## First-time setup (only when STATUS=SETUP_NEEDED)

### Step 1: Create a Google Cloud project

Tell the user:
> 1. Go to https://console.cloud.google.com/ and sign in
> 2. Create a new project (or select an existing one)
> 3. In the left menu: **APIs & Services → Library** → search **"Gmail API"** → **Enable**
> 4. Then: **APIs & Services → Credentials** → **"+ Create Credentials" → OAuth client ID**
> 5. If prompted for the OAuth consent screen: choose **"External"**, fill in app name (e.g. "Claude Gmail"), your email, save. Then in **Audience**, make sure it's set to **External** (not Internal) so personal Gmail accounts can connect.
> 6. Application type: **"Application de bureau" / "Desktop app"** → any name → **Create**
> 7. Click **Download JSON** → this is your `credentials.json` (usually goes to Downloads)
> 8. **Tell me where the file is** (e.g. "it's in my Downloads") and I'll take it from there!

Once the user provides the file, explain what will happen next **before** doing anything:

> Parfait ! Voici ce que je vais faire :
> 1. Copier le fichier dans `outputs/.gmail-accounts/credentials.json`
> 2. Lancer un script d'authentification qui affichera une URL à ouvrir dans votre navigateur
> 3. Vous vous connecterez avec le compte Gmail à ajouter et autoriserez l'accès
> 4. Le token sera sauvegardé localement — votre compte sera prêt
>
> Je procède ?

Then copy the file:

```bash
mkdir -p "$ACCTS_DIR/tokens"
cp <path_from_user> "$ACCTS_DIR/credentials.json"
```

### Step 2: Add the first account

Proceed to **Adding a new account** below.

---

## Adding a new account

1. Ask for a friendly name if not given (e.g. "pro", "perso")
2. Run the setup script:

```bash
python3 "$SETUP" \
  --credentials "$CREDS" \
  --tokens-dir "$TOKENS" \
  --name <account_name> \
  --persist-dir "$PERSIST"
```

3. The script prints a URL. Tell the user:
   > Ouvre cette URL dans ton navigateur, connecte-toi avec le compte Gmail à ajouter, autorise l'accès.
   > - Si la page affiche **"Compte connecté !"** → dis-le moi, c'est bon.
   > - Si tu vois une erreur **"localhost inaccessible"** → colle-moi l'URL complète de la barre d'adresse.

4. **If the user pastes a redirect URL** (e.g. `http://localhost:PORT/?...&code=4/0A...`):

```bash
# Extract code and PORT from the URL, then:
python3 "$SETUP" \
  --credentials "$CREDS" \
  --tokens-dir "$TOKENS" \
  --name <account_name> \
  --persist-dir "$PERSIST" \
  --redirect-uri http://localhost:PORT/ \
  --code <CODE>
```

5. Confirm success: "Le compte **<name>** (<email>) est connecté !"

---

## Listing connected accounts

```bash
python3 "$CLIENT" --credentials "$CREDS" --tokens-dir "$TOKENS" list-accounts
```

---

## Performing Gmail actions

```bash
python3 "$CLIENT" \
  --credentials "$CREDS" \
  --tokens-dir "$TOKENS" \
  --account <name|name1,name2|all> \
  <action> [options]
```

### Available actions

| Action | Description | Key options |
|--------|-------------|-------------|
| `list-messages` | List recent emails | `--query "is:unread"`, `--max 20` |
| `get-message` | Read a full email | `--id <msg_id>` |
| `send` | Send a new email | `--to`, `--subject`, `--body`, `--attachment <path>` |
| `reply` | Reply to an email (threaded) | `--id <msg_id>`, `--body` |
| `search` | Search emails | `--query <Gmail query>` |
| `list-labels` | List all labels | — |
| `create-label` | Create a label | `--label <name>` |
| `apply-label` | Apply a label | `--id <msg_id>`, `--label <name>` |
| `trash` | Move to trash | `--id <msg_id>` |

### Key behaviors

**Replying**: Always use `reply` (not `send`) for existing threads — it preserves threading with `In-Reply-To`/`References` headers.

**Attachments**: Use `--attachment <path>` with `send`.

**Multi-account search**: Use `--account all`.

### Examples

```bash
# List 10 unread from "pro"
python3 "$CLIENT" --credentials "$CREDS" --tokens-dir "$TOKENS" --account pro \
  list-messages --query "is:unread" --max 10

# Threaded reply
python3 "$CLIENT" --credentials "$CREDS" --tokens-dir "$TOKENS" --account dianepro \
  reply --id 19d0741a486d5f2f --body "Merci, je m'en occupe !"

# Send with attachment
python3 "$CLIENT" --credentials "$CREDS" --tokens-dir "$TOKENS" --account pro \
  send --to "contact@example.com" --subject "Fichier joint" \
  --body "Voici le fichier." --attachment /path/to/file.pdf

# Search across all accounts
python3 "$CLIENT" --credentials "$CREDS" --tokens-dir "$TOKENS" --account all \
  search --query "from:client@example.com newer_than:7d"
```

---

## Error handling

- **Token expired**: Re-run `setup_account.py` for that account (or add `--force`)
- **Scope error**: Re-run `setup_account.py --force` to re-authenticate with full scopes
- **credentials.json not found**: Walk the user through First-time setup
- **Account not found**: Run `list-accounts`, check the name spelling

---

## Privacy note

OAuth tokens grant access to Gmail and are stored locally — they never leave the machine.
