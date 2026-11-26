"""Local OAuth flow that writes backend/token.json (development only).

    cd backend
    python scripts/generate_token.py
"""
import os
import sys

# Allow `python scripts/generate_token.py` from backend/: make the `app` package importable
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402

from app.core.config import GOOGLE_SCOPES as SCOPES  # noqa: E402  (same least-privilege scopes as the app)

def generate_gmail_token():
    base_dir = BACKEND_DIR
    credentials_path = os.path.join(base_dir, 'credentials.json')
    token_path = os.path.join(base_dir, 'token.json')
    
    if not os.path.exists(credentials_path):
        print("Error: credentials.json missing in the backend folder!")
        return

    flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
    creds = flow.run_local_server(port=0, open_browser=False)
    
    with open(token_path, 'w') as token:
        token.write(creds.to_json())
    print("\n🎉 Success: token.json file successfully created!")

if __name__ == '__main__':
    generate_gmail_token()
