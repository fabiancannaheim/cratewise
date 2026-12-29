"""/api/answers: what the user said about songs, as a file and back (D-114)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths
from cratewise.core import answers
from cratewise.core.jobs import JobRunner

router = APIRouter(prefix="/api/answers", tags=["answers"])
Conn = Annotated[sqlite3.Connection, Depends(db)]

INBOX = "answers-inbox"  # in the data folder: a file on its way in


@router.get("")
def answers_summary(conn: Conn) -> dict[str, int]:
    return answers.summary(conn)


@router.get("/file")
def answers_file(conn: Conn) -> Response:
    text = json.dumps(answers.export(conn), ensure_ascii=False, indent=1)
    name = f"cratewise-answers-{date.today().isoformat()}.json"
    return Response(
        text.encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/open", status_code=202)
async def answers_open(
    request: Request,
    paths: Annotated[AppPaths, Depends(app_paths)],
    jobs: Annotated[JobRunner, Depends(runner)],
) -> dict[str, int]:
    """The bytes of such a file. Read and checked by a job."""
    folder = paths.data_dir / INBOX
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{uuid.uuid4().hex}.json"
    size = 0
    try:
        with file.open("wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > answers.MAX_BYTES:
                    raise HTTPException(413, "The file is too large to be Cratewise answers.")
                f.write(part)
        job = await run_in_threadpool(jobs.submit, "answers_file", {"file": str(file)})
    except BaseException:
        file.unlink(missing_ok=True)
        raise
    return {"job_id": job}
