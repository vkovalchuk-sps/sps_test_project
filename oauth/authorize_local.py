"""
Authorization Code flow only — JSON tokens on stdout.

Run from project root: python -m oauth.authorize_local
"""

from __future__ import annotations

import json
import sys

from .sps_oauth import run_authorization_code_flow


def main() -> None:
    tokens = run_authorization_code_flow()
    print(json.dumps(tokens, indent=2, ensure_ascii=False))
    refresh = tokens.get("refresh_token")
    if refresh:
        sys.stderr.write(
            "\nAdd to .env or use OAUTH_TOKEN_PATH:\n"
            "OAUTH_REFRESH_TOKEN=" + str(refresh) + "\n"
        )
    else:
        sys.stderr.write(
            "\nrefresh_token missing — check offline_access scope on the Application.\n"
        )


if __name__ == "__main__":
    main()
