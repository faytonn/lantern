"""Starting imports: persist the uploaded file and enqueue an import job."""

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DatasetImport, ProcessingJob
from app.models.enums import JobType
from app.services import jobs
from app.services.datasets.importer import DUPLICATE_STRATEGIES
from app.services.datasets.parsers import FIELDS, ParseError


def start_import(
    session: Session,
    project_id: uuid.UUID,
    user_id: uuid.UUID | None,
    filename: str,
    content: bytes,
    file_format: str,
    mapping: dict | None,
    options: dict | None,
) -> tuple[DatasetImport, ProcessingJob]:
    options = {"duplicate_strategy": "mark", "default_language": "en", "auto_pipeline": True, **(options or {})}
    if options["duplicate_strategy"] not in DUPLICATE_STRATEGIES:
        raise ParseError(f"duplicate_strategy must be one of {', '.join(DUPLICATE_STRATEGIES)}")
    if mapping and set(mapping) - set(FIELDS):
        raise ParseError(f"Unknown mapping fields: {', '.join(sorted(set(mapping) - set(FIELDS)))}")
    record = DatasetImport(
        id=uuid.uuid4(),
        project_id=project_id,
        user_id=user_id,
        filename=Path(filename).name[:255] or "upload",
        file_format=file_format,
        mapping=mapping or {},
        options=options,
    )
    session.add(record)
    session.flush()
    upload_dir = Path(get_settings().upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    path = upload_dir / f"{record.id}.{file_format}"
    path.write_bytes(content)
    job = jobs.enqueue(session, project_id, JobType.IMPORT, {"import_id": str(record.id), "path": str(path.resolve())}, user_id)
    record.job_id = job.id
    session.flush()
    return record, job
