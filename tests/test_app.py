from __future__ import annotations

import io
import os
import re
import shutil
import zipfile
from pathlib import Path

import pytest


TEST_DATA = Path(os.environ["SHOWME_DATA_DIR"])

from showme_server.app import SETUP_TOKEN_PATH, create_app, with_page_title  # noqa: E402


@pytest.fixture(autouse=True)
def reset_server_data():
    shutil.rmtree(TEST_DATA, ignore_errors=True)
    TEST_DATA.mkdir(parents=True)
    yield


def site_zip(files: dict[str, bytes | str]) -> io.BytesIO:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    output.seek(0)
    return output


def setup_server(client, password: str = "x") -> None:
    token = SETUP_TOKEN_PATH.read_text(encoding="utf-8").strip()
    response = client.post(
        "/setup",
        data={"token": token, "password": password, "confirmation": password},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Your pages" in response.data


def create_api_token(client, name: str = "Test machine") -> str:
    page = client.get("/admin/tokens")
    match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    assert match
    response = client.post(
        "/admin/tokens",
        data={"csrf_token": match.group(1).decode(), "name": name},
    )
    assert response.status_code == 200
    token_match = re.search(rb'<code id="generated-api-token">([^<]+)</code>', response.data)
    assert token_match
    assert b'data-copy-target="generated-api-token"' in response.data
    return token_match.group(1).decode()


def test_complete_page_lifecycle():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    setup_server(client)
    with app.app_context():
        from showme_server.app import get_db

        assert get_db().execute("SELECT COUNT(*) FROM api_tokens").fetchone()[0] == 0
    api_token = create_api_token(client)
    headers = {"Authorization": f"Bearer {api_token}"}
    empty_dashboard = client.get("/admin")
    empty_version = re.search(rb'data-dashboard-version="([^"]+)"', empty_dashboard.data)
    assert empty_version

    response = client.post(
        "/api/pages",
        headers=headers,
        data={
            "title": "Test report",
            "visibility": "public",
            "site": (site_zip({"index.html": "<h1>Hello</h1><img src='./assets/dot.txt'>", "assets/dot.txt": "asset"}), "site.zip"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    page = response.get_json()
    page_id = page["id"]
    assert page["machine"] == "Test machine"
    assert page["description"] == ""
    assert page["url"] == f"http://showme.test/p/{page_id}/"
    served = client.get(f"/p/{page_id}/").data
    assert b"<title>Test report</title>" in served
    assert b"<h1>Hello</h1><img src='./assets/dot.txt'>" in served
    assert client.get(f"/p/{page_id}/assets/dot.txt").data == b"asset"
    published_dashboard = client.get("/admin")
    published_version = re.search(rb'data-dashboard-version="([^"]+)"', published_dashboard.data)
    assert published_version and published_version.group(1) != empty_version.group(1)
    assert f'data-page-id="{page_id}"'.encode() in published_dashboard.data
    assert b'data-page-search' in published_dashboard.data
    assert b'data-machine-filter' in published_dashboard.data
    assert re.search(rb'data-showme-asset="style" href="/static/style\.css\?v=[a-f0-9]{12}"', published_dashboard.data)
    assert re.search(rb'data-showme-asset="script" src="/static/app\.js\?v=[a-f0-9]{12}"', published_dashboard.data)
    assert b'<option value="Test machine">Test machine</option>' in published_dashboard.data
    assert b'data-machine="Test machine"' in published_dashboard.data

    csrf_match = re.search(rb'name="csrf_token" value="([^"]+)"', published_dashboard.data)
    assert csrf_match
    edit_page = client.get(f"/admin/pages/{page_id}/edit")
    assert edit_page.status_code == 200
    assert b"Edit page details" in edit_page.data
    response = client.post(
        f"/admin/pages/{page_id}/edit",
        data={
            "csrf_token": csrf_match.group(1).decode(),
            "title": "Benchmark & notes",
            "description": "GPU findings for the August comparison.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Benchmark &amp; notes" in response.data
    assert b"GPU findings for the August comparison." in response.data
    assert b"gpu findings for the august comparison." in response.data
    renamed_page = client.get(f"/p/{page_id}/").data
    assert b"<title>Benchmark &amp; notes</title>" in renamed_page
    assert b"<h1>Hello</h1>" in renamed_page
    api_page = client.get("/api/pages", headers=headers).get_json()["pages"][0]
    assert api_page["description"] == "GPU findings for the August comparison."

    download = client.get(f"/admin/pages/{page_id}/download")
    assert download.status_code == 200
    assert download.mimetype == "application/zip"
    assert f"Benchmark-notes-{page_id}.zip" in download.headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(download.data)) as archive:
        root = f"Benchmark-notes-{page_id}"
        assert sorted(archive.namelist()) == [f"{root}/assets/dot.txt", f"{root}/index.html"]
        assert archive.read(f"{root}/index.html") == b"<h1>Hello</h1><img src='./assets/dot.txt'>"
        assert archive.read(f"{root}/assets/dot.txt") == b"asset"

    anonymous = app.test_client()
    assert anonymous.get(f"/admin/pages/{page_id}/download").status_code == 302
    assert anonymous.get(f"/api/pages/{page_id}/source").status_code == 401
    source = client.get(f"/api/pages/{page_id}/source", headers=headers)
    assert source.status_code == 200
    assert source.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(source.data)) as archive:
        assert sorted(archive.namelist()) == ["assets/dot.txt", "index.html"]
        assert archive.read("index.html") == b"<h1>Hello</h1><img src='./assets/dot.txt'>"
    assert client.get("/api/pages/does-not-exist/source", headers=headers).status_code == 404

    original_url = page["url"]
    response = client.put(
        f"/api/pages/{page_id}/content",
        headers=headers,
        data={
            "title": "Updated report",
            "site": (site_zip({"index.html": "<h1>Updated</h1>", "assets/new.txt": "new asset"}), "site.zip"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    updated = response.get_json()
    assert updated["url"] == original_url
    assert updated["title"] == "Updated report"
    assert updated["description"] == "GPU findings for the August comparison."
    assert b"<title>Updated report</title><h1>Updated</h1>" in client.get(f"/p/{page_id}/").data
    assert client.get(f"/p/{page_id}/assets/new.txt").data == b"new asset"
    assert client.get(f"/p/{page_id}/assets/dot.txt").status_code == 404

    response = client.put(
        f"/api/pages/{page_id}/content",
        headers=headers,
        data={
            "description": "Expanded to include September latency results.",
            "site": (site_zip({"index.html": "<h1>Updated</h1>", "assets/new.txt": "new asset"}), "site.zip"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json()["description"] == "Expanded to include September latency results."

    response = client.put(
        f"/api/pages/{page_id}/content",
        headers=headers,
        data={"site": (site_zip({"notes.txt": "missing index"}), "site.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert b"<h1>Updated</h1>" in client.get(f"/p/{page_id}/").data

    dashboard = client.get("/admin")
    csrf_match = re.search(rb'name="csrf_token" value="([^"]+)"', dashboard.data)
    assert csrf_match
    response = client.post(
        f"/admin/pages/{page_id}/visibility",
        data={"csrf_token": csrf_match.group(1).decode(), "visibility": "private"},
    )
    assert response.status_code == 200
    passcode_match = re.search(rb'<code id="generated-passcode-[^"]+">([^<]+)</code>', response.data)
    assert passcode_match
    passcode = passcode_match.group(1).decode()
    assert len(passcode) == 14 and passcode.isalnum()
    assert f'data-copy-target="generated-passcode-{page_id}"'.encode() in response.data
    assert response.data.find(b"Private passcode") > response.data.find(page_id.encode())
    assert b"Enter its passcode" in client.get(f"/p/{page_id}/").data

    response = client.post(
        f"/p/{page_id}/unlock", data={"passcode": f"  {passcode}\n"}, follow_redirects=True
    )
    assert response.status_code == 200
    assert b"<h1>Updated</h1>" in response.data

    response = client.patch(f"/api/pages/{page_id}", headers=headers, json={"visibility": "public"})
    assert response.get_json()["visibility"] == "public"

    response = client.patch(f"/api/pages/{page_id}", headers=headers, json={"status": "archived"})
    assert response.get_json()["status"] == "archived"
    assert client.get(f"/p/{page_id}/").status_code == 404

    response = client.patch(f"/api/pages/{page_id}", headers=headers, json={"status": "active"})
    assert response.get_json()["status"] == "active"
    assert client.get(f"/p/{page_id}/").status_code == 200

    assert client.delete(f"/api/pages/{page_id}", headers=headers).status_code == 204
    assert client.get(f"/p/{page_id}/").status_code == 404


def test_upload_validation_and_authentication():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    assert client.get("/api/pages").status_code == 401


def test_page_title_is_replaced_without_touching_body():
    document = "<!doctype html><html><head><title>Old title</title></head><body><h1>Old title stays here</h1></body></html>"
    result = with_page_title(document, "New <name>")
    assert "<title>New &lt;name&gt;</title>" in result
    assert "<h1>Old title stays here</h1>" in result
    assert result.count("<title>") == 1


def test_setup_and_dashboard_are_hardened():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    assert client.get("/setup?token=wrong").status_code in {302, 404}
    response = client.get("/admin")
    assert response.status_code == 302
    login = client.get("/admin/login")
    assert login.headers["Content-Security-Policy"].startswith("default-src 'self'")
    assert login.headers["Cache-Control"] == "no-store"


def test_rejects_unsafe_and_incomplete_archives():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    # Install a known test token directly; only its hash is persisted.
    with app.app_context():
        from showme_server.app import get_db, hash_secret, utcnow

        get_db().execute(
            "INSERT OR IGNORE INTO api_tokens(name, token_hash, created_at) VALUES(?, ?, ?)",
            ("validation", hash_secret("validation-token"), utcnow()),
        )
        get_db().commit()
    headers = {"Authorization": "Bearer validation-token"}

    missing_index = client.post(
        "/api/pages",
        headers=headers,
        data={"site": (site_zip({"report.html": "no index"}), "site.zip")},
        content_type="multipart/form-data",
    )
    assert missing_index.status_code == 400
    assert "index.html" in missing_index.get_json()["error"]

    unsafe = client.post(
        "/api/pages",
        headers=headers,
        data={"site": (site_zip({"index.html": "ok", "../escape.txt": "bad"}), "site.zip")},
        content_type="multipart/form-data",
    )
    assert unsafe.status_code == 400
    assert "unsafe path" in unsafe.get_json()["error"]


def _login_and_csrf(client) -> str:
    setup_server(client)
    match = re.search(rb'name="csrf_token" value="([^"]+)"', client.get("/admin").data)
    assert match
    return match.group(1).decode()


def _insert_page(app, page_id: str, title: str, status: str = "active") -> None:
    with app.app_context():
        from showme_server.app import SITES_DIR, get_db, utcnow

        now = utcnow()
        get_db().execute(
            "INSERT INTO pages(id, title, visibility, status, created_at, updated_at) VALUES(?, ?, 'public', ?, ?, ?)",
            (page_id, title, status, now, now),
        )
        get_db().commit()
        (SITES_DIR / page_id).mkdir(parents=True, exist_ok=True)
        (SITES_DIR / page_id / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")


def test_pin_and_group_organisation():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    csrf = _login_and_csrf(client)
    _insert_page(app, "pageone", "First")
    _insert_page(app, "pagetwo", "Second")

    # Pinning does not change the content timestamp and lists the page first.
    with app.app_context():
        from showme_server.app import get_db

        before = get_db().execute("SELECT updated_at FROM pages WHERE id = 'pageone'").fetchone()[0]
    response = client.post("/admin/pages/pageone/pin", data={"csrf_token": csrf, "pinned": "1"}, follow_redirects=True)
    assert response.status_code == 200
    assert b'data-section="pinned"' in response.data
    pinned_section = response.data.split(b'data-section="pinned"')[1].split(b'data-section="rest"')[0]
    assert b'data-page-id="pageone"' in pinned_section
    assert b'data-page-id="pagetwo"' not in pinned_section
    with app.app_context():
        from showme_server.app import get_db

        row = get_db().execute("SELECT pinned, updated_at FROM pages WHERE id = 'pageone'").fetchone()
        assert row[0] == 1 and row[1] == before
    assert client.post("/admin/pages/pageone/pin", data={"pinned": "1"}).status_code == 403
    assert client.post("/admin/pages/missing/pin", data={"csrf_token": csrf, "pinned": "1"}).status_code == 404

    # Groups: create from a page menu, reuse by name, rename, delete (pages survive).
    client.post("/admin/pages/pageone/group", data={"csrf_token": csrf, "new_group": "Benchmarks"})
    client.post("/admin/pages/pagetwo/group", data={"csrf_token": csrf, "new_group": "benchmarks"})
    with app.app_context():
        from showme_server.app import get_db

        groups = get_db().execute("SELECT id, name FROM page_groups").fetchall()
        assert [tuple(group) for group in groups] == [(groups[0][0], "Benchmarks")]
        group_id = groups[0][0]
        assert get_db().execute("SELECT COUNT(*) FROM pages WHERE group_id = ?", (group_id,)).fetchone()[0] == 2
    dashboard = client.get("/admin").data
    assert f'data-view="group-{group_id}"'.encode() in dashboard
    assert f'data-group="group-{group_id}"'.encode() in dashboard

    client.post(f"/admin/groups/{group_id}/rename", data={"csrf_token": csrf, "name": "Perf runs"})
    assert b"Perf runs" in client.get("/admin").data
    client.post("/admin/pages/pagetwo/group", data={"csrf_token": csrf, "group_id": ""})
    client.post("/admin/groups", data={"csrf_token": csrf, "name": "Empty"})
    client.post(f"/admin/groups/{group_id}/delete", data={"csrf_token": csrf})
    with app.app_context():
        from showme_server.app import get_db

        assert get_db().execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 2
        assert get_db().execute("SELECT COUNT(*) FROM pages WHERE group_id IS NOT NULL").fetchone()[0] == 0
        assert [row[0] for row in get_db().execute("SELECT name FROM page_groups")] == ["Empty"]

    # Archiving reads clearly as "offline" and the public link stops serving.
    response = client.post("/admin/pages/pagetwo/status", data={"csrf_token": csrf, "status": "archived"}, follow_redirects=True)
    assert b"Offline" in response.data
    assert client.get("/p/pagetwo/").status_code == 404
    # The API shape is unchanged by dashboard organisation.
    with app.app_context():
        from showme_server.app import get_db, hash_secret, utcnow

        get_db().execute(
            "INSERT INTO api_tokens(name, token_hash, created_at) VALUES(?, ?, ?)",
            ("t", hash_secret("org-token"), utcnow()),
        )
        get_db().commit()
    api_page = client.get("/api/pages", headers={"Authorization": "Bearer org-token"}).get_json()["pages"][0]
    assert "pinned" not in api_page and "group_id" not in api_page


def test_older_database_migrates_with_organisation_columns():
    import sqlite3

    from showme_server.app import DB_PATH

    connection = sqlite3.connect(DB_PATH)
    connection.executescript(
        """
        CREATE TABLE admin (id INTEGER PRIMARY KEY CHECK (id = 1), password_hash TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, csrf_token TEXT NOT NULL, expires_at INTEGER NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE api_tokens (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, last_used_at TEXT);
        CREATE TABLE pages (id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', visibility TEXT NOT NULL CHECK (visibility IN ('public', 'private')), passcode_hash TEXT, status TEXT NOT NULL CHECK (status IN ('active', 'archived')), source_name TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO pages VALUES ('legacy1', 'Legacy', 'old', 'public', NULL, 'active', 'Mac', '2025-01-01T00:00:00+00:00', '2025-01-01T00:00:00+00:00');
        """
    )
    connection.commit()
    connection.close()

    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    with app.app_context():
        from showme_server.app import get_db

        columns = {row[1] for row in get_db().execute("PRAGMA table_info(pages)")}
        assert {"pinned", "group_id"} <= columns
        row = get_db().execute("SELECT title, pinned, group_id FROM pages WHERE id = 'legacy1'").fetchone()
        assert tuple(row) == ("Legacy", 0, None)
    # Running startup again is a no-op.
    create_app({"TESTING": True, "SECURE_COOKIES": False})


def test_appearance_choice_is_remembered_and_rendered():
    app = create_app({"TESTING": True, "SECURE_COOKIES": False})
    client = app.test_client()
    csrf = _login_and_csrf(client)

    page = client.get("/admin").data
    assert b"data-theme=" not in page.split(b"<head>")[0]
    assert b'<meta name="color-scheme" content="light dark">' in page

    assert client.get("/admin/appearance").status_code == 200
    assert client.post("/admin/appearance", data={"theme": "dark"}).status_code == 403
    assert client.post("/admin/appearance", data={"csrf_token": csrf, "theme": "neon"}).status_code == 400

    response = client.post("/admin/appearance", data={"csrf_token": csrf, "theme": "dark", "next": "/admin/tokens"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/tokens")
    assert "showme_theme=dark" in response.headers["Set-Cookie"]
    page = client.get("/admin").data
    assert b'<html lang="en" data-theme="dark">' in page
    assert b'<meta name="color-scheme" content="dark">' in page
    # The choice also applies to the sign-in screen and the private-page gate.
    assert b'data-theme="dark"' in app.test_client(use_cookies=False).get(
        "/admin/login", headers={"Cookie": "showme_theme=dark"}
    ).data

    response = client.post("/admin/appearance", data={"csrf_token": csrf, "theme": "light", "next": "//evil.example/"})
    assert response.headers["Location"].endswith("/admin/appearance")
    assert b'data-theme="light"' in client.get("/admin/settings").data

    client.post("/admin/appearance", data={"csrf_token": csrf, "theme": "system"})
    assert b"data-theme=" not in client.get("/admin").data.split(b"<head>")[0]
    # Unknown cookie values fall back to the system appearance.
    assert b'data-theme="' not in app.test_client(use_cookies=False).get(
        "/admin/login", headers={"Cookie": "showme_theme=<x>"}
    ).data.split(b"<head>")[0]
