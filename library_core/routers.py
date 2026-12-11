class MigrationRouter:
    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return False if db == 'read' else None
