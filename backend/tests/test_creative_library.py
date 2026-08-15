from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.gateway.creative_library.ingest import run_import_job
from app.gateway.creative_library.store import CreativeLibraryStore
from app.gateway.routers import creative_library


def test_run_import_job_creates_idea_and_chunks(tmp_path) -> None:
    store = CreativeLibraryStore(base_dir=tmp_path)
    library = store.create_library("default", name="Pet hooks")
    job = store.create_job(
        "default",
        "https://example.com/videos/great-hook.mp4",
        library_id=library["id"],
        tags=["pet"],
        notes="Good opening contrast.",
    )

    completed = run_import_job("default", job["id"], store=store, download_video=False)

    assert completed is not None
    assert completed["status"] == "completed"
    idea = store.get_idea("default", completed["idea_id"])
    assert idea is not None
    assert idea["library_id"] == library["id"]
    assert idea["platform"] == "example.com"
    assert "pet" in idea["tags"]
    assert idea["analysis"]["notes"] == "Good opening contrast."
    assert idea["status"] == "ready_with_warnings"
    assert idea["chunks"]
    assert all(chunk["library_id"] == library["id"] for chunk in idea["chunks"])
    assert any(chunk["metadata"]["section"] == "hook" for chunk in idea["chunks"])


def test_creative_library_routes_import_and_search(tmp_path, monkeypatch) -> None:
    store = CreativeLibraryStore(base_dir=tmp_path)
    monkeypatch.setattr(creative_library, "get_creative_library_store", lambda: store)

    app = FastAPI()
    app.include_router(creative_library.router)

    with TestClient(app) as client:
        libraries_response = client.get("/api/creative-library/libraries")
        assert libraries_response.status_code == 200
        default_library_id = libraries_response.json()["items"][0]["id"]

        create_library_response = client.post(
            "/api/creative-library/libraries",
            json={"name": "萌宠", "description": "宠物类视频创意"},
        )
        assert create_library_response.status_code == 200
        pet_library_id = create_library_response.json()["id"]

        response = client.post(
            "/api/creative-library/import-url",
            json={
                "url": "https://www.douyin.com/video/1234567890",
                "library_id": pet_library_id,
                "download_video": False,
                "process_now": True,
                "tags": ["萌宠"],
            },
        )
        assert response.status_code == 200
        job = response.json()["job"]
        assert job["status"] == "completed"
        assert job["idea_id"]

        ideas_response = client.get(f"/api/creative-library/ideas?library_id={pet_library_id}")
        assert ideas_response.status_code == 200
        ideas = ideas_response.json()["items"]
        assert len(ideas) == 1
        assert ideas[0]["platform"] == "douyin"
        assert ideas[0]["library_id"] == pet_library_id

        default_ideas_response = client.get(f"/api/creative-library/ideas?library_id={default_library_id}")
        assert default_ideas_response.status_code == 200
        assert default_ideas_response.json()["items"] == []

        search_response = client.post(
            "/api/creative-library/search",
            json={"query": "opening hook", "library_id": pet_library_id, "limit": 5},
        )
        assert search_response.status_code == 200
        results = search_response.json()["items"]
        assert len(results) == 1
        assert results[0]["idea"]["id"] == job["idea_id"]


def test_import_url_rejects_invalid_url(tmp_path, monkeypatch) -> None:
    store = CreativeLibraryStore(base_dir=tmp_path)
    monkeypatch.setattr(creative_library, "get_creative_library_store", lambda: store)

    app = FastAPI()
    app.include_router(creative_library.router)

    with TestClient(app) as client:
        response = client.post(
            "/api/creative-library/import-url",
            json={"url": "not-a-url"},
        )

    assert response.status_code == 422
    assert "Only http(s)" in response.json()["detail"]


def test_fastgpt_library_requires_and_binds_existing_dataset(tmp_path, monkeypatch) -> None:
    store = CreativeLibraryStore(base_dir=tmp_path)
    monkeypatch.setattr(creative_library, "get_creative_library_store", lambda: store)

    app = FastAPI()
    app.include_router(creative_library.router)

    with TestClient(app) as client:
        missing_response = client.post(
            "/api/creative-library/libraries",
            json={"name": "FastGPT library", "knowledge_backend": "fastgpt"},
        )
        assert missing_response.status_code == 422
        assert len(store.list_libraries("default")) == 1

        linked_response = client.post(
            "/api/creative-library/libraries",
            json={
                "name": "FastGPT library",
                "knowledge_backend": "fastgpt",
                "external_dataset_id": "dataset-123",
            },
        )
        assert linked_response.status_code == 200
        external = linked_response.json()["external"]
        assert external["provider"] == "fastgpt"
        assert external["dataset_id"] == "dataset-123"
        assert external["source"] == "existing_dataset"
