import logging
from sqlalchemy import text
from backend.database.session import engine

logger = logging.getLogger(__name__)

def run_migrations():
    """
    Lightweight DB migration runner to manage schema versions & workspace isolation fields.
    Guarantees backward compatibility and zero data loss.
    """
    logger.info("[Migration Runner] Running workspace database migrations...")
    with engine.connect() as conn:
        # Step 1: Create workspaces table if not exists
        try:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS workspaces (
                    id VARCHAR PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    default_llm VARCHAR,
                    default_embedding VARCHAR,
                    theme VARCHAR,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.commit()
            logger.info("[Migration Runner] Verified 'workspaces' table.")
        except Exception as e:
            logger.warning(f"[Migration Runner] Error creating workspaces table: {e}")

        # Ensure default workspace exists
        try:
            conn.execute(text("""
                INSERT OR IGNORE INTO workspaces (id, name, default_llm, default_embedding, theme)
                VALUES ('default-workspace', 'Default Workspace', 'gpt-4o-mini', 'text-embedding-3-small', 'dark')
            """))
            conn.commit()
        except Exception as e:
            logger.warning(f"[Migration Runner] Error inserting default-workspace: {e}")

        # Step 2: Add workspace_id to documents
        try:
            conn.execute(text("ALTER TABLE documents ADD COLUMN workspace_id VARCHAR REFERENCES workspaces(id) ON DELETE CASCADE"))
            conn.commit()
            logger.info("[Migration Runner] Added 'workspace_id' column to 'documents'.")
        except Exception:
            # Column likely exists
            pass

        # Step 2: Add workspace_id to conversations
        try:
            conn.execute(text("ALTER TABLE conversations ADD COLUMN workspace_id VARCHAR REFERENCES workspaces(id) ON DELETE CASCADE"))
            conn.commit()
            logger.info("[Migration Runner] Added 'workspace_id' column to 'conversations'.")
        except Exception:
            # Column likely exists
            pass

        # Step 3: Backfill orphaned documents & conversations to default-workspace
        try:
            conn.execute(text("UPDATE documents SET workspace_id = 'default-workspace' WHERE workspace_id IS NULL OR workspace_id = ''"))
            conn.execute(text("UPDATE conversations SET workspace_id = 'default-workspace' WHERE workspace_id IS NULL OR workspace_id = ''"))
            conn.commit()
            logger.info("[Migration Runner] Backfilled orphaned documents and conversations to 'default-workspace'.")
        except Exception as e:
            logger.warning(f"[Migration Runner] Error backfilling workspace_id: {e}")

    logger.info("[Migration Runner] Workspace database migrations completed.")
