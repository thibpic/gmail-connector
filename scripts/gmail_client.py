#!/usr/bin/env python3
"""
gmail_client.py — Perform Gmail operations on one or more named accounts.

Usage:
    python3 gmail_client.py \
        --credentials <path/to/credentials.json> \
        --tokens-dir <path/to/tokens/> \
        --account <name|comma,separated|all> \
        <action> [options]

Actions:
    list-accounts                           List all connected accounts
    list-messages  [--query Q] [--max N]    List messages (default: last 20)
    get-message    --id MSG_ID              Read a full message
    send           --to TO --subject S --body B [--attachment PATH]
    reply          --id MSG_ID --body B     Reply to a message (threaded)
    search         --query Q               Search with Gmail query syntax
    list-labels                            List all labels
    create-label   --label NAME            Create a label
    apply-label    --id MSG_ID --label NAME Apply a label
    trash          --id MSG_ID             Move to trash
"""

import argparse
import base64
import json
import os
import sys
import warnings
warnings.filterwarnings("ignore")

_local_site = os.path.expanduser("~/.local/lib/python3.10/site-packages")
if os.path.isdir(_local_site):
    sys.path.insert(0, _local_site)

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import mimetypes

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

SCOPES = [
    "https://mail.google.com/",
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/gmail.modify",
]


# ─── Credential helpers ────────────────────────────────────────────────────────

def load_credentials(token_path, credentials_path):
    if not os.path.exists(token_path):
        raise FileNotFoundError(f"Token introuvable : {token_path}. Lancez setup_account.py d'abord.")
    data = json.load(open(token_path))
    creds = Credentials(
        token=data.get("token"),
        refresh_token=data.get("refresh_token"),
        token_uri=data.get("token_uri"),
        client_id=data.get("client_id"),
        client_secret=data.get("client_secret"),
        scopes=data.get("scopes", SCOPES),
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        data["token"] = creds.token
        with open(token_path, "w") as f:
            json.dump(data, f, indent=2)
        # Also update persistent store if configured
        persist_dir = os.environ.get("GMAIL_PERSIST_DIR")
        if persist_dir:
            persist_path = os.path.join(persist_dir, "tokens", os.path.basename(token_path))
            try:
                os.makedirs(os.path.dirname(persist_path), exist_ok=True)
                with open(persist_path, "w") as f:
                    json.dump(data, f, indent=2)
                os.chmod(persist_path, 0o600)
            except OSError:
                pass  # Best-effort persistence
    return creds


def get_service(account_name, tokens_dir, credentials_path):
    token_path = os.path.join(tokens_dir, f"{account_name}.json")
    creds = load_credentials(token_path, credentials_path)
    return build("gmail", "v1", credentials=creds)


def resolve_accounts(account_arg, tokens_dir):
    all_accounts = [f[:-5] for f in os.listdir(tokens_dir) if f.endswith(".json")]
    if account_arg == "all":
        return sorted(all_accounts)
    names = [n.strip() for n in account_arg.split(",")]
    for name in names:
        if name not in all_accounts:
            raise ValueError(f"Compte '{name}' introuvable. Disponibles : {all_accounts}")
    return names


# ─── Message helpers ────────────────────────────────────────────────────────────

def get_headers(msg):
    return {h["name"]: h["value"] for h in msg["payload"].get("headers", [])}


def extract_body(payload):
    """Recursively extract plain text body."""
    if payload.get("mimeType") == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
    for part in payload.get("parts", []):
        result = extract_body(part)
        if result:
            return result
    return ""


def encode_message(msg):
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")


def build_send_message(to, subject, body, attachment_path=None):
    """Build a MIME message for sending, optionally with an attachment."""
    if attachment_path:
        msg = MIMEMultipart()
        msg.attach(MIMEText(body, "plain", "utf-8"))
        mime_type, _ = mimetypes.guess_type(attachment_path)
        main_type, sub_type = (mime_type or "application/octet-stream").split("/", 1)
        with open(attachment_path, "rb") as f:
            part = MIMEBase(main_type, sub_type)
            part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment",
                        filename=os.path.basename(attachment_path))
        msg.attach(part)
    else:
        msg = MIMEMultipart()
        msg.attach(MIMEText(body, "plain", "utf-8"))

    msg["to"] = to
    msg["subject"] = subject
    return msg


# ─── Actions ───────────────────────────────────────────────────────────────────

def action_list_accounts(tokens_dir, credentials_path, args):
    token_files = [f for f in os.listdir(tokens_dir) if f.endswith(".json")]
    if not token_files:
        print("Aucun compte connecté. Lancez setup_account.py d'abord.")
        return
    print(f"{'NOM':<20} {'EMAIL'}")
    print("-" * 60)
    for tf in sorted(token_files):
        name = tf[:-5]
        try:
            service = get_service(name, tokens_dir, credentials_path)
            profile = service.users().getProfile(userId="me").execute()
            print(f"{name:<20} {profile['emailAddress']}")
        except Exception as e:
            print(f"{name:<20} ⚠ Erreur : {e}")


def action_list_messages(service, account_name, args):
    query = args.query or ""
    max_results = args.max or 20
    result = service.users().messages().list(
        userId="me", q=query, maxResults=max_results
    ).execute()
    messages = result.get("messages", [])
    if not messages:
        print(f"[{account_name}] Aucun message trouvé.")
        return
    print(f"\n[{account_name}] {len(messages)} messages :")
    print(f"  {'ID':<20} {'DE':<35} {'SUJET'}")
    print("  " + "-" * 85)
    for m in messages:
        msg = service.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"]
        ).execute()
        h = get_headers(msg)
        print(f"  {m['id']:<20} {h.get('From','')[:33]:<35} {h.get('Subject','')[:50]}")


def action_get_message(service, account_name, args):
    if not args.id:
        print("Erreur : --id requis"); sys.exit(1)
    msg = service.users().messages().get(userId="me", id=args.id, format="full").execute()
    h = get_headers(msg)
    print(f"\n[{account_name}] Message {args.id}")
    print(f"De      : {h.get('From','')}")
    print(f"À       : {h.get('To','')}")
    print(f"Date    : {h.get('Date','')}")
    print(f"Sujet   : {h.get('Subject','')}")
    print("-" * 60)
    print(extract_body(msg["payload"]) or "(Pas de corps texte)")


def action_send(service, account_name, args):
    if not args.to or not args.subject or not args.body:
        print("Erreur : --to, --subject et --body sont requis"); sys.exit(1)

    msg = build_send_message(args.to, args.subject, args.body, args.attachment)
    result = service.users().messages().send(
        userId="me", body={"raw": encode_message(msg)}
    ).execute()
    print(f"[{account_name}] ✓ Email envoyé ! ID : {result['id']}")


def action_reply(service, account_name, args):
    """Reply to a message, properly threaded (includes original message quoted below)."""
    if not args.id or not args.body:
        print("Erreur : --id et --body sont requis pour reply"); sys.exit(1)

    # Fetch the original message to get thread info and headers
    orig = service.users().messages().get(userId="me", id=args.id, format="full").execute()
    h = get_headers(orig)
    thread_id = orig["threadId"]

    # Build reply headers
    subject = h.get("Subject", "")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    # Determine reply-to address
    reply_to = h.get("Reply-To") or h.get("From", "")

    # Get sender's own email for the From field (used in quoted header)
    profile = service.users().getProfile(userId="me").execute()
    sender_email = profile["emailAddress"]

    # Build quoted original body
    orig_body = extract_body(orig["payload"]) or ""
    orig_date = h.get("Date", "")
    orig_from = h.get("From", "")
    quoted = "\n\n---\nLe {date}, {sender} a écrit :\n\n{body}".format(
        date=orig_date,
        sender=orig_from,
        body="\n".join(f"> {line}" for line in orig_body.splitlines()),
    )

    full_body = args.body + quoted

    # Build MIME message
    msg = MIMEMultipart()
    msg["To"] = reply_to
    msg["Subject"] = subject
    msg["In-Reply-To"] = h.get("Message-ID", "")
    msg["References"] = h.get("References", "") + " " + h.get("Message-ID", "")
    msg.attach(MIMEText(full_body, "plain", "utf-8"))

    result = service.users().messages().send(
        userId="me",
        body={"raw": encode_message(msg), "threadId": thread_id}
    ).execute()
    print(f"[{account_name}] ✓ Réponse envoyée dans le fil ! ID : {result['id']}")


def action_search(service, account_name, args):
    if not args.query:
        print("Erreur : --query requis"); sys.exit(1)
    result = service.users().messages().list(
        userId="me", q=args.query, maxResults=args.max or 20
    ).execute()
    messages = result.get("messages", [])
    print(f"\n[{account_name}] {len(messages)} résultat(s) pour : {args.query}")
    for m in messages:
        msg = service.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"]
        ).execute()
        h = get_headers(msg)
        print(f"  {m['id']:<20} {h.get('Date','')[:16]:<18} {h.get('Subject','')[:50]}")


def action_list_labels(service, account_name, args):
    result = service.users().labels().list(userId="me").execute()
    labels = result.get("labels", [])
    print(f"\n[{account_name}] Labels :")
    for label in sorted(labels, key=lambda x: x["name"]):
        print(f"  {label['id']:<30} {label['name']}")


def action_create_label(service, account_name, args):
    if not args.label:
        print("Erreur : --label requis"); sys.exit(1)
    result = service.users().labels().create(userId="me", body={"name": args.label}).execute()
    print(f"[{account_name}] ✓ Label '{args.label}' créé (ID : {result['id']})")


def action_apply_label(service, account_name, args):
    if not args.id or not args.label:
        print("Erreur : --id et --label requis"); sys.exit(1)
    labels_result = service.users().labels().list(userId="me").execute()
    label_map = {l["name"]: l["id"] for l in labels_result.get("labels", [])}
    label_id = label_map.get(args.label)
    if not label_id:
        print(f"Label '{args.label}' introuvable. Lancez list-labels."); sys.exit(1)
    service.users().messages().modify(
        userId="me", id=args.id, body={"addLabelIds": [label_id]}
    ).execute()
    print(f"[{account_name}] ✓ Label '{args.label}' appliqué au message {args.id}")


def action_trash(service, account_name, args):
    if not args.id:
        print("Erreur : --id requis"); sys.exit(1)
    service.users().messages().trash(userId="me", id=args.id).execute()
    print(f"[{account_name}] ✓ Message {args.id} déplacé dans la corbeille")


# ─── Main ──────────────────────────────────────────────────────────────────────

ACTION_MAP = {
    "list-messages": action_list_messages,
    "get-message": action_get_message,
    "send": action_send,
    "reply": action_reply,
    "search": action_search,
    "list-labels": action_list_labels,
    "create-label": action_create_label,
    "apply-label": action_apply_label,
    "trash": action_trash,
}


def main():
    parser = argparse.ArgumentParser(description="Gmail multi-compte")
    parser.add_argument("--credentials", required=True)
    parser.add_argument("--tokens-dir", required=True)
    parser.add_argument("--account", default=None)
    parser.add_argument("action")
    parser.add_argument("--query", "-q")
    parser.add_argument("--max", "-n", type=int, default=20)
    parser.add_argument("--id")
    parser.add_argument("--to")
    parser.add_argument("--subject")
    parser.add_argument("--body")
    parser.add_argument("--label")
    parser.add_argument("--attachment", help="Path to file to attach (for send action)")
    args = parser.parse_args()

    if args.action == "list-accounts":
        action_list_accounts(args.tokens_dir, args.credentials, args)
        return

    if not args.account:
        print("Erreur : --account requis"); sys.exit(1)

    accounts = resolve_accounts(args.account, args.tokens_dir)
    action_fn = ACTION_MAP.get(args.action)
    if not action_fn:
        print(f"Action inconnue : {args.action}")
        print(f"Actions disponibles : {list(ACTION_MAP.keys())}")
        sys.exit(1)

    for account_name in accounts:
        try:
            service = get_service(account_name, args.tokens_dir, args.credentials)
            action_fn(service, account_name, args)
        except Exception as e:
            print(f"[{account_name}] ✗ Erreur : {e}")


if __name__ == "__main__":
    main()
