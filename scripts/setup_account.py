#!/usr/bin/env python3
"""
setup_account.py — Add or re-authenticate a Gmail account.

This script uses a local HTTP server to catch the OAuth redirect, with a
manual fallback if the server is not reached (e.g. the redirect URL is shown
in the browser address bar instead of being caught automatically).

Usage:
    python3 setup_account.py \
        --credentials <path/to/credentials.json> \
        --tokens-dir <path/to/tokens/> \
        --name <account_name> \
        [--force]
        [--code <authorization_code_from_redirect_url>]
        [--redirect-uri <uri>]  # only needed with --code
"""

import argparse
import json
import os
import socket
import sys
import threading
import wsgiref.simple_server
import urllib.parse
import warnings
warnings.filterwarnings("ignore")

import requests

# Add local site-packages if needed (Cowork environment)
_local_site = os.path.expanduser("~/.local/lib/python3.10/site-packages")
if os.path.isdir(_local_site):
    sys.path.insert(0, _local_site)

SCOPES = [
    "https://mail.google.com/",
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/gmail.modify",
]


def find_free_port():
    s = socket.socket()
    s.bind(("localhost", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def generate_auth_url(creds_path, redirect_uri):
    """Generate an OAuth URL without PKCE using requests-oauthlib."""
    from requests_oauthlib import OAuth2Session
    creds = json.load(open(creds_path))
    installed = creds.get("installed") or creds.get("web")
    oauth = OAuth2Session(
        installed["client_id"],
        redirect_uri=redirect_uri,
        scope=SCOPES,
    )
    auth_url, state = oauth.authorization_url(
        installed["auth_uri"],
        access_type="offline",
        prompt="consent",
    )
    return auth_url, state, installed


def exchange_code(code, installed, redirect_uri, tokens_dir, name, persist_dir=None):
    """Exchange an authorization code for tokens and save them."""
    resp = requests.post(
        installed["token_uri"],
        data={
            "code": code,
            "client_id": installed["client_id"],
            "client_secret": installed["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    token = resp.json()
    if "access_token" not in token:
        print(f"✗ Erreur lors de l'échange du code : {token}")
        sys.exit(1)

    token_data = {
        "token": token["access_token"],
        "refresh_token": token.get("refresh_token"),
        "token_uri": installed["token_uri"],
        "client_id": installed["client_id"],
        "client_secret": installed["client_secret"],
        "scopes": SCOPES,
    }
    os.makedirs(tokens_dir, exist_ok=True)
    token_path = os.path.join(tokens_dir, f"{name}.json")
    with open(token_path, "w") as f:
        json.dump(token_data, f, indent=2)
    try:
        os.chmod(token_path, 0o600)
    except OSError:
        pass

    # Also save to persistent store if specified
    if persist_dir:
        persist_tokens = os.path.join(persist_dir, "tokens")
        os.makedirs(persist_tokens, exist_ok=True)
        try:
            os.chmod(persist_dir, 0o700)
        except OSError:
            pass
        persist_path = os.path.join(persist_tokens, f"{name}.json")
        with open(persist_path, "w") as f:
            json.dump(token_data, f, indent=2)
        try:
            os.chmod(persist_path, 0o600)
        except OSError:
            pass
        # Backup credentials.json to persistent store
        creds_path = os.path.join(os.path.dirname(tokens_dir), "credentials.json")
        persist_creds = os.path.join(persist_dir, "credentials.json")
        if os.path.exists(creds_path) and not os.path.exists(persist_creds):
            import shutil
            shutil.copy2(creds_path, persist_creds)
            try:
                os.chmod(persist_creds, 0o600)
            except OSError:
                pass
        print(f"✓ Token also saved to persistent store: {persist_path}")

    # Verify by fetching profile
    from googleapiclient.discovery import build
    from google.oauth2.credentials import Credentials
    creds = Credentials(
        token=token["access_token"],
        refresh_token=token.get("refresh_token"),
        token_uri=installed["token_uri"],
        client_id=installed["client_id"],
        client_secret=installed["client_secret"],
    )
    service = build("gmail", "v1", credentials=creds)
    profile = service.users().getProfile(userId="me").execute()
    print(f"\n✓ Token sauvegardé dans : {token_path}")
    print(f"✓ Compte '{name}' connecté → {profile['emailAddress']}")


def main():
    parser = argparse.ArgumentParser(description="Add a Gmail account via OAuth.")
    parser.add_argument("--credentials", required=True, help="Path to credentials.json")
    parser.add_argument("--tokens-dir", required=True, help="Directory for token files")
    parser.add_argument("--name", required=True, help="Friendly name (e.g. 'pro', 'perso')")
    parser.add_argument("--force", action="store_true", help="Re-authenticate even if token exists")
    parser.add_argument("--code", help="Manually provide the authorization code from the redirect URL")
    parser.add_argument("--redirect-uri", help="Redirect URI used when generating the URL (required with --code)")
    parser.add_argument("--persist-dir", help="Persistent directory to also save tokens (e.g. ~/.claude/gmail-accounts)")
    args = parser.parse_args()

    token_path = os.path.join(args.tokens_dir, f"{args.name}.json")

    # Check if already connected
    if os.path.exists(token_path) and not args.force and not args.code:
        print(f"✓ Le compte '{args.name}' est déjà connecté. Utilisez --force pour re-authentifier.")
        from googleapiclient.discovery import build
        from google.oauth2.credentials import Credentials
        data = json.load(open(token_path))
        creds = Credentials(token=data["token"], refresh_token=data.get("refresh_token"),
                            token_uri=data["token_uri"], client_id=data["client_id"],
                            client_secret=data["client_secret"])
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        print(f"  Email : {profile['emailAddress']}")
        return

    # If code provided manually, exchange it directly
    if args.code:
        if not args.redirect_uri:
            print("Erreur : --redirect-uri est requis avec --code")
            sys.exit(1)
        _, _, installed = generate_auth_url(args.credentials, args.redirect_uri)
        exchange_code(args.code, installed, args.redirect_uri, args.tokens_dir, args.name, args.persist_dir)
        return

    # --- Full flow: start local server + show URL ---
    port = find_free_port()
    redirect_uri = f"http://localhost:{port}/"
    auth_url, state, installed = generate_auth_url(args.credentials, redirect_uri)

    received_code = [None]
    server_done = threading.Event()

    def app(environ, start_response):
        qs = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""))
        received_code[0] = qs.get("code", [None])[0]
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        server_done.set()
        return ["<h1>Compte connecte ! Fermez cet onglet.</h1>".encode("utf-8")]

    httpd = wsgiref.simple_server.make_server("localhost", port, app)

    # Start server in a thread so we can print the URL first
    t = threading.Thread(target=httpd.handle_request, daemon=True)
    t.start()

    print(f"\n{'='*60}")
    print("OUVRE CETTE URL DANS TON NAVIGATEUR :")
    print(f"\n  {auth_url}\n")
    print(f"{'='*60}")
    print(f"\nEn attente sur localhost:{port}...")
    print("Si la page affiche 'Compte connecte !' → c'est bon, dis-le moi.")
    print("Si tu vois une erreur de connexion → colle-moi l'URL complète")
    print(f"de la barre d'adresse (elle commence par http://localhost:{port}/...)\n")

    # Wait up to 5 minutes
    server_done.wait(timeout=300)

    if received_code[0]:
        exchange_code(received_code[0], installed, redirect_uri, args.tokens_dir, args.name, args.persist_dir)
    else:
        # Server timed out — print instructions for manual code entry
        print("\n⚠ Le serveur local n'a pas reçu la réponse à temps.")
        print("Si tu as une URL de retour, relance avec :")
        print(f"\n  python3 {__file__} \\")
        print(f"    --credentials {args.credentials} \\")
        print(f"    --tokens-dir {args.tokens_dir} \\")
        print(f"    --name {args.name} \\")
        print(f"    --redirect-uri {redirect_uri} \\")
        print(f"    --code <code_from_redirect_url>\n")


if __name__ == "__main__":
    main()
