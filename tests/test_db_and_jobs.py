from fastapi.testclient import TestClient

from src import web
from src.db import Database


def _add_job(db: Database, title: str, link: str, platform: str = "zhaopin") -> int:
    job_id = db.insert_job(
        {
            "platform": platform,
            "title": title,
            "company": "示例公司",
            "salary": "15-25K",
            "location": "杭州",
            "experience": "3-5年",
            "desc": "岗位描述",
            "link": link,
        },
        "Java后端开发",
    )
    assert job_id
    return job_id


def _score(db: Database, job_id: int, score: int):
    db.insert_score(job_id, {"score": score, "reasons": [], "risks": [], "recommend": score >= 70})


def test_insert_job_deduplicates_by_link(tmp_path):
    db = Database(str(tmp_path / "db.sqlite"))
    first = _add_job(db, "Java 后端", "https://example.com/1")
    second = db.insert_job({"title": "Java 后端", "link": "https://example.com/1"})

    assert first
    assert second is None
    assert db.job_exists("https://example.com/1") is True
    assert db.job_exists("https://example.com/2") is False
    db.close()


def test_pending_applications_uses_latest_score_and_threshold(tmp_path):
    db = Database(str(tmp_path / "db.sqlite"))
    job_id = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, job_id, 55)
    _score(db, job_id, 88)

    pending = db.get_pending_applications(limit=10, min_score=70)
    assert len(pending) == 1  # 同一职位只有一行，取最新评分
    assert pending[0]["score"] == 88

    assert db.get_pending_applications(limit=10, min_score=90) == []
    db.close()


def test_failed_application_can_retry_but_applied_is_excluded(tmp_path):
    db = Database(str(tmp_path / "db.sqlite"))
    job_id = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, job_id, 85)

    db.record_application(job_id, "failed")
    assert len(db.get_pending_applications(limit=10)) == 1

    db.record_application(job_id, "applied")
    assert db.get_pending_applications(limit=10) == []
    db.close()


def test_stats_do_not_double_count_duplicate_scores(tmp_path):
    db = Database(str(tmp_path / "db.sqlite"))
    job_id = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, job_id, 80)
    _score(db, job_id, 85)
    _add_job(db, "Python 后端", "https://example.com/2")

    stats = db.stats()
    assert stats["total_jobs"] == 2
    assert stats["candidates"] == 1
    assert stats["total_applied"] == 0

    db.record_application(job_id, "applied")
    assert db.stats()["total_applied"] == 1
    db.close()


def _client_with_db(tmp_path, monkeypatch):
    db_path = tmp_path / "api.sqlite"
    cfg = {"database": {"path": str(db_path)}}
    monkeypatch.setattr(web, "load_config_sync", lambda: cfg)
    return TestClient(web.app), db_path


def test_jobs_api_no_duplicate_rows_and_latest_score(tmp_path, monkeypatch):
    client, db_path = _client_with_db(tmp_path, monkeypatch)
    db = Database(str(db_path))
    j1 = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, j1, 60)
    _score(db, j1, 90)
    j2 = _add_job(db, "Python 后端", "https://example.com/2")
    _score(db, j2, 50)
    db.close()

    data = client.get("/api/jobs").json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    assert data["items"][0]["id"] == j1
    assert data["items"][0]["score"] == 90

    filtered = client.get("/api/jobs", params={"min_score": 70}).json()
    assert filtered["total"] == 1
    assert [item["id"] for item in filtered["items"]] == [j1]

    page = client.get("/api/jobs", params={"offset": 1, "limit": 1}).json()
    assert page["total"] == 2
    assert len(page["items"]) == 1
    assert page["items"][0]["id"] == j2

    assert client.get("/api/jobs", params={"limit": 0}).status_code == 422


def test_jobs_api_applied_flag_ignores_failed_attempts(tmp_path, monkeypatch):
    client, db_path = _client_with_db(tmp_path, monkeypatch)
    db = Database(str(db_path))
    job_id = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, job_id, 85)
    db.record_application(job_id, "failed")
    db.close()

    item = client.get("/api/jobs").json()["items"][0]
    assert item["applied"] == 0

    db = Database(str(db_path))
    db.record_application(job_id, "applied")
    db.close()

    item = client.get("/api/jobs").json()["items"][0]
    assert item["applied"] == 1


def test_job_detail_and_stats_use_latest_score(tmp_path, monkeypatch):
    client, db_path = _client_with_db(tmp_path, monkeypatch)
    db = Database(str(db_path))
    job_id = _add_job(db, "Java 后端", "https://example.com/1")
    _score(db, job_id, 65)
    _score(db, job_id, 91)
    db.close()

    detail = client.get(f"/api/jobs/{job_id}").json()
    assert detail["score"] == 91

    stats = client.get("/api/stats").json()
    assert stats["total_jobs"] == 1
    assert stats["candidates"] == 1
    assert client.get("/api/jobs/9999").status_code == 404
