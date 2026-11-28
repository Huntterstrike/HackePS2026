from datetime import datetime, timezone
from pathlib import PurePosixPath

from backend.app import config
from backend.app.common import db


MAX_VIDEO_BYTES = 50 * 1024 * 1024
VIDEO_EXTENSIONS = {"video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov"}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def bucket():
    return db().storage.from_(config.WALKAROUND_BUCKET)


def job_update(inspection_id, video, expected, **fields):
    return (
        db().table("inspections").update({"video": video, **fields})
        .eq("id", inspection_id).eq("status", "draft")
        .eq("video->>id", video["id"]).eq("video->>analysis_status", expected)
        .execute().data
    )


def publish_evidence(damages):
    paths = {
        view["storage_path"]
        for damage in damages
        for view in damage.get("evidence_views", [])
        if view.get("storage_path")
    }
    if not paths:
        return damages
    signed = bucket().create_signed_urls(sorted(paths), config.SIGNED_URL_TTL)
    urls = {item["path"]: (item.get("signedURL") or item.get("signedUrl")) for item in signed}
    result = []
    for damage in damages:
        views = []
        for view in damage.get("evidence_views", []):
            path = view.get("storage_path")
            views.append({
                "id": PurePosixPath(path).stem if path else view.get("id"),
                "url": urls.get(path),
                "timestamp_s": view.get("timestamp_s"),
                "bbox": view.get("bbox"),
            })
        result.append({**damage, "evidence": views[0] if views else None, "evidence_views": views})
    return result


def launch_cloud_job(inspection_id, video_id):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    with AuthorizedSession(credentials) as session:
        response = session.post(
            f"https://run.googleapis.com/v2/{config.WALKAROUND_JOB}:run",
            json={"overrides": {"containerOverrides": [{"args": [inspection_id, video_id]}]}},
            timeout=20,
        )
        response.raise_for_status()
