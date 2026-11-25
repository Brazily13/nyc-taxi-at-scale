"""Set up the local Cognito stand-in (moto) for scripts/dev.sh.

Creates a user pool + web client shaped like the real one (infra/terraform/app.tf), adds the
local accounts, writes web/public/config.json for the page, and prints the API's environment
variables as shell exports.

Local accounts come from .dev-users (git-ignored, one "email password" per line), so they are
back after every restart. A load-test account is always added.
"""
import json
import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
REGION = "eu-north-1"
ENDPOINT = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9229"

idp = boto3.client("cognito-idp", region_name=REGION, endpoint_url=ENDPOINT,
                   aws_access_key_id="local", aws_secret_access_key="local")
pool = idp.create_user_pool(
    PoolName="nyc-taxi-users-local", UsernameAttributes=["email"], AutoVerifiedAttributes=["email"],
    Policies={"PasswordPolicy": {"MinimumLength": 8, "RequireUppercase": False, "RequireLowercase": False,
                                 "RequireNumbers": False, "RequireSymbols": False}})["UserPool"]["Id"]
client = idp.create_user_pool_client(
    UserPoolId=pool, ClientName="web", GenerateSecret=False,
    ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    PreventUserExistenceErrors="ENABLED")["UserPoolClient"]["ClientId"]

users = [("loadtest@example.com", "loadtest-password-123")]
seed = ROOT / ".dev-users"
if seed.exists():
    for line in seed.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and not line.lstrip().startswith("#"):
            users.append((parts[0], parts[1]))
for email, password in users:
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS",
                          UserAttributes=[{"Name": "email", "Value": email},
                                          {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=password, Permanent=True)
    print(f"echo '   local account: {email}'")

# The page talks to the local Cognito through the API server (/__cognito): moto has no CORS.
(ROOT / "web" / "public" / "config.json").write_text(json.dumps(
    {"region": REGION, "userPoolId": pool, "clientId": client, "endpoint": "/__cognito", "local": True}, indent=2))

print(f"export COGNITO_REGION={REGION} COGNITO_USER_POOL_ID={pool} COGNITO_CLIENT_ID={client}")
print(f"export COGNITO_JWKS_URL={ENDPOINT}/{pool}/.well-known/jwks.json COGNITO_LOCAL_ENDPOINT={ENDPOINT}/")
