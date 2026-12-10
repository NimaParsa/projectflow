"""cPanel "Setup Python App" (Phusion Passenger) entry point.

cPanel generates its own passenger_wsgi.py when the application is created; replace its content with this file.
Settings come from the .env file next to this file (see deploy/cpanel/env.cpanel.example) or from the environment
variables entered in the cPanel Python App page."""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.cpanel")

from config.wsgi import application  # noqa: E402,F401
