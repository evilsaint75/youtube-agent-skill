"""Store the Google Desktop OAuth client secret without echoing it."""
from getpass import getpass

from youtube_agent.credentials import KeyringCredentialVault

secret = getpass("Paste Google Desktop OAuth client secret (input hidden): ").strip()
if not secret:
    raise SystemExit("No secret entered; nothing was stored.")
vault = KeyringCredentialVault()
vault.set_application_secret(secret)
print("Google Desktop OAuth client secret stored in the operating-system credential vault.")
