import os
import secrets
import subprocess
import sys


def main():
    build_environment = os.environ.copy()
    build_environment["DJANGO_DEBUG"] = "False"
    build_environment.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(64))

    subprocess.run(
        [sys.executable, "manage.py", "collectstatic", "--noinput"],
        check=True,
        env=build_environment,
    )
    subprocess.run(
        ["uv", "run", "pywrangler", "deploy"],
        check=True,
    )


if __name__ == "__main__":
    main()
