"""Run only on owner's local computer. Never run in CI or redirect into repo."""
import os
import sys
from cryptography.fernet import Fernet

if __name__ == '__main__':
    if os.environ.get('CI') or os.environ.get('GITHUB_ACTIONS') or not sys.stdout.isatty():
        raise SystemExit('Local interactive terminal only / فقط ترمینال محلی')
    print(Fernet.generate_key().decode('ascii'))
