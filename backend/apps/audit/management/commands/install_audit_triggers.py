"""Install (or remove) DB triggers that make audit_auditlog append-only at the database level.

Kept as a command, not a migration: creating triggers needs the TRIGGER privilege (and, with binary logging,
SUPER or log_bin_trust_function_creators), which a hosted MariaDB may not grant to the application user.
Application-level immutability (model + queryset guards) is always active regardless.
"""
from django.core.management.base import BaseCommand
from django.db import connection

TABLE = "audit_auditlog"
TRIGGERS = {
    "audit_auditlog_no_update": "BEFORE UPDATE",
    "audit_auditlog_no_delete": "BEFORE DELETE",
}


class Command(BaseCommand):
    help = "Install DB-level append-only triggers on the audit table (use --remove to drop them)."

    def add_arguments(self, parser):
        parser.add_argument("--remove", action="store_true")

    def handle(self, *args, **opts):
        with connection.cursor() as cur:
            for name, when in TRIGGERS.items():
                cur.execute(f"DROP TRIGGER IF EXISTS {name}")
                if not opts["remove"]:
                    cur.execute(
                        f"CREATE TRIGGER {name} {when} ON {TABLE} FOR EACH ROW "
                        f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_auditlog is append-only'"
                    )
        self.stdout.write(self.style.SUCCESS("Audit triggers removed." if opts["remove"] else "Audit triggers installed."))
