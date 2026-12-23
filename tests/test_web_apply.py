from fastapi.testclient import TestClient

from src import web
from src.db import Database


def _setup_env(tmp_path, monkeypatch, apply_enabled=True, apply_result=True, start_error=None):
    db_path = tmp_path / "test.db"
    cfg = {
        "database": {"path": str(db_path)},
        "apply": {"enabled": apply_enabled},
    }
    monkeypatch.setattr(web, "load_config_sync", lambda: cfg)

    db = Database(str(db_path))
    job_id = db.insert_job(
        {
            "title": "Java 后端工程师",
            "company": "示例科技",
            "salary": "15-25K",
            "location": "杭州",
            "link": "https://example.com/job/100",
        },
        "Java后端开发",
    )
    db.insert_score(job_id, {"score": 88, "reasons": [], "risks": [], "recommend": True})
    db.close()

    events = {"started": 0, "closed": 0, "apply_one": 0}

    class FakeCDP:
        def __init__(self, *args, **kwargs):
            pass

        async def start_proxy(self):
            events["started"] += 1
            if start_error:
                raise RuntimeError(start_error)
            return True

        async def close(self):
            events["closed"] += 1

    class FakeApplicant:
        def __init__(self, cdp, interval=0):
            self.cdp = cdp

        async def apply_one(self, job):
            events["apply_one"] += 1
            return apply_result

    monkeypatch.setattr(web, "CDPClient", FakeCDP)
    monkeypatch.setattr(web, "Applicant", FakeApplicant)

    return job_id, db_path, events


def test_apply_rejects_when_disabled(tmp_path, monkeypatch):
    job_id, _, _ = _setup_env(tmp_path, monkeypatch, apply_enabled=False)

    r = TestClient(web.app).post(f"/api/apply/{job_id}")

    assert r.status_code == 400
    assert "未启用" in r.json()["detail"]


def test_apply_returns_404_for_missing_job(tmp_path, monkeypatch):
    _, _, _ = _setup_env(tmp_path, monkeypatch)

    r = TestClient(web.app).post("/api/apply/9999")

    assert r.status_code == 404


def test_apply_records_success(tmp_path, monkeypatch):
    job_id, db_path, events = _setup_env(tmp_path, monkeypatch, apply_result=True)

    r = TestClient(web.app).post(f"/api/apply/{job_id}")

    assert r.status_code == 200
    assert r.json() == {"success": True, "job_id": job_id, "status": "applied"}
    assert events["started"] == 1 and events["closed"] == 1 and events["apply_one"] == 1

    db = Database(str(db_path))
    cur = db._conn.cursor()
    cur.execute("SELECT status FROM applications WHERE job_id = ?", (job_id,))
    assert [row["status"] for row in cur.fetchall()] == ["applied"]
    db.close()


def test_apply_records_failure_and_allows_retry(tmp_path, monkeypatch):
    job_id, db_path, _ = _setup_env(tmp_path, monkeypatch, apply_result=False)
    client = TestClient(web.app)

    r = client.post(f"/api/apply/{job_id}")

    assert r.status_code == 200
    assert r.json()["success"] is False
    assert r.json()["status"] == "failed"

    db = Database(str(db_path))
    cur = db._conn.cursor()
    cur.execute("SELECT status FROM applications WHERE job_id = ?", (job_id,))
    assert [row["status"] for row in cur.fetchall()] == ["failed"]
    db.close()

    # 失败记录不应阻止再次投递
    r2 = client.post(f"/api/apply/{job_id}")
    assert r2.status_code == 200
    assert r2.json()["success"] is False


def test_apply_returns_400_when_already_applied(tmp_path, monkeypatch):
    job_id, db_path, events = _setup_env(tmp_path, monkeypatch)
    db = Database(str(db_path))
    db.record_application(job_id, "applied")
    db.close()

    r = TestClient(web.app).post(f"/api/apply/{job_id}")

    assert r.status_code == 400
    assert "已投递" in r.json()["detail"]
    assert events["apply_one"] == 0


def test_apply_returns_502_when_cdp_start_fails(tmp_path, monkeypatch):
    job_id, db_path, events = _setup_env(tmp_path, monkeypatch, start_error="浏览器未启动")

    r = TestClient(web.app).post(f"/api/apply/{job_id}")

    assert r.status_code == 502
    assert "浏览器未启动" in r.json()["detail"]
    assert events["closed"] == 1  # 出错时也会释放 CDP 客户端
