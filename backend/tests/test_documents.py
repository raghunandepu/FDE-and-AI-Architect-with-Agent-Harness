from backend.database import split_sections


def test_list_sections(client):
    wording = client.get("/api/documents/wording/sections").json()
    assert len(wording) == 12
    manual = client.get("/api/documents/manual/sections").json()
    assert len(manual) == 14
    assert manual[0] == {
        "document": "manual",
        "number": 1,
        "title": "Purpose and scope",
    }


def test_get_section(client):
    section = client.get("/api/documents/wording/sections/3").json()
    assert section["title"] == "Trip Delay"
    assert section["text"].startswith("## 3. Trip Delay")
    assert "## 4." not in section["text"]


def test_search_documents(client):
    hits = client.get("/api/documents/search/receipts").json()
    assert hits[0]["document"] == "manual"
    assert hits[0]["title"] == "Meals without receipts"
    assert "receipt" in hits[0]["excerpt"].lower()


def test_search_with_no_match(client):
    assert client.get("/api/documents/search/zzzzqq").json() == []


def test_unknown_document_or_section(client):
    assert client.get("/api/documents/leaflet/sections").status_code == 404
    assert client.get("/api/documents/manual/sections/99").status_code == 404


def test_a_section_with_no_body():
    rows = split_sections("manual", "# Title\n\n## 1. First\n\n## 2. Second\n\nText\n")
    assert rows == [
        ("manual", 1, "First", "## 1. First"),
        ("manual", 2, "Second", "## 2. Second\n\nText"),
    ]


def test_record_a_read_step(client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    response = client.post(
        "/api/claims/CLM-1001/steps",
        json={"kind": "read", "content": "Wording 3. Trip Delay"},
    )
    assert response.status_code == 200
