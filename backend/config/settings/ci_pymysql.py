"""Test settings that force the pure-Python PyMySQL driver (what cPanel hosts without a compiler use)."""
import sys

import pymysql

pymysql.install_as_MySQLdb()
sys.modules.pop("MySQLdb._mysql", None)

from .test import *  # noqa: E402,F401,F403
