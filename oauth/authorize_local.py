"""
Лише Authorization Code flow — JSON токенів у stdout.

Запуск з кореня проєкту: python -m oauth.authorize_local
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
            "\nДодайте у .env або використайте OAUTH_TOKEN_PATH:\n"
            "OAUTH_REFRESH_TOKEN=" + str(refresh) + "\n"
        )
    else:
        sys.stderr.write(
            "\nrefresh_token відсутній — перевірте scope offline_access у Application.\n"
        )


if __name__ == "__main__":
    main()
