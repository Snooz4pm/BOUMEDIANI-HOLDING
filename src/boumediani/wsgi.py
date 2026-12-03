import os
import sys
from pathlib import Path

from django.core.wsgi import get_wsgi_application

src_dir = str(Path(__file__).resolve().parents[1])
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "boumediani.settings")

application = get_wsgi_application()
