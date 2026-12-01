"""Adds starter dashboards that a running installation does not have yet (new templates, folders).

    uv run python -m scripts.install_dashboards        # or inside the api container: python -m scripts.install_dashboards

Idempotent: a template already present in a project (same template_key) is not created again; its folder is set
from the template. User-made dashboards are never touched.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.models import load_all_models
from app.modules.bi.models import Dashboard
from app.modules.bi.service import create_from_template, templates
from app.modules.iam.models import Organization, Project


async def main() -> None:
    load_all_models()
    async with get_sessionmaker()() as db:
        created = moved = 0
        for org in (await db.execute(select(Organization))).scalars():
            projects = list((await db.execute(select(Project).where(Project.org_id == org.id))).scalars())
            existing = {
                (d.project_id, d.template_key): d
                for d in (await db.execute(select(Dashboard).where(Dashboard.org_id == org.id))).scalars()
            }
            for i, tpl in enumerate(templates()):
                targets = [None] if tpl.get("scope") == "portfolio" else [p for p in projects if not p.archived]
                for p in targets:
                    d = existing.get((p.id if p else None, tpl["key"]))
                    if d is None:
                        await create_from_template(db, org.id, p, tpl, None, 100 + i)
                        created += 1
                    elif d.folder != tpl.get("folder", ""):
                        d.folder = tpl.get("folder", "")
                        moved += 1
        await db.commit()
        print(f"создано дашбордов: {created}, разложено по папкам: {moved}")


if __name__ == "__main__":
    asyncio.run(main())
