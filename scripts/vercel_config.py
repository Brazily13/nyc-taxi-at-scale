"""Plan C: write build/vercel/ — the static site plus vercel.json — for a Vercel deployment.

Vercel serves only the front end (HTML/JS/CSS on its CDN). Every /api/* request is rewritten to our
API Gateway on AWS, so the page and the API stay on one origin (no CORS), and login (Cognito), the
API (Lambda) and all data stay on AWS. The same security headers as CloudFront's policy are set.

  python scripts/vercel_config.py https://<api-id>.execute-api.eu-north-1.amazonaws.com eu-north-1
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(api_url: str, region: str) -> None:
    api_url = api_url.rstrip("/")
    if not api_url.startswith("https://"):
        raise SystemExit("API URL must start with https://")
    out = ROOT / "build" / "vercel"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "web" / "public", out)
    csp = "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        f"connect-src 'self' https://cognito-idp.{region}.amazonaws.com",
        "frame-ancestors 'none'",
    ])
    security = [
        {"key": "Strict-Transport-Security", "value": "max-age=31536000; includeSubDomains"},
        {"key": "X-Content-Type-Options", "value": "nosniff"},
        {"key": "X-Frame-Options", "value": "DENY"},
        {"key": "Referrer-Policy", "value": "strict-origin-when-cross-origin"},
        {"key": "Content-Security-Policy", "value": csp},
    ]
    config = {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "cleanUrls": False,
        "trailingSlash": False,
        "rewrites": [{"source": "/api/:path*", "destination": f"{api_url}/api/:path*"}],
        # The Cache-Control rules never overlap (no reliance on which of two matching rules wins), and
        # /api/* keeps the API's own caching: data private for 60 s, errors no-store.
        "headers": [
            {"source": "/(.*)", "headers": security},
            {"source": "/((?!vendor/|api/).*)", "headers": [{"key": "Cache-Control", "value": "no-cache"}]},
            {"source": "/vendor/(.*)", "headers": [{"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}]},
        ],
    }
    (out / "vercel.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"build/vercel ready: {sum(1 for _ in out.rglob('*') if _.is_file())} files, /api/* -> {api_url}/api/*")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
