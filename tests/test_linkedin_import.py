"""Profile read in the archive that LinkedIn gives back to its member."""

from __future__ import annotations

import io
import zipfile

import pytest

from services import linkedin_import
from services.companies import CompanyError
from services.linkedin_import import _month, read_linkedin
from tests.test_company_api import candidate, client  # noqa: F401 - fixtures

FILES = {
    "Profile.csv": 'First Name,Last Name,Headline,Summary,Websites\nJeanne,Martin,Vendeuse conseil,"J\'aime le contact.\nTrès, très.","[OTHER:https://jeanne.example,OTHER:https://github.com/jeanne]"\n',
    "Positions.csv": "Company Name,Title,Description,Location,Started On,Finished On\nAtelier Nova,Vendeuse,Conseil et caisse,\"Lyon, Rhône, France\",Mar 2021,\nBoulangerie Paul,Employée de vente,,,2018,Feb 2021\n",
    "Education.csv": "School Name,Start Date,End Date,Notes,Degree Name,Activities\nLycée Ampère,2016,2018,,BTS Management commercial opérationnel,Théâtre\n",
    "Skills.csv": "Name\nVente\nCaisse\nvente\n",
    "Languages.csv": "Name,Proficiency\nEnglish,Professional working proficiency\nFrançais,Native or bilingual proficiency\n",
    "Certifications.csv": "Name,Url,Authority,Started On,Finished On,License Number\nSST,,INRS,Jun 2022,,\n",
    "Volunteering.csv": "Company Name,Role,Cause,Started On,Finished On,Description\nCroix-Rouge,Bénévole,,,,\n",
    "messages.csv": "FROM,CONTENT\nPaul,SECRET\n",
    "Connections.csv": "First Name,Last Name\nPaul,SECRET\n",
}


def _archive(files: dict[str, str], folder: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(folder + name, text)
    return buffer.getvalue()


def test_whole_archive():
    found = read_linkedin([("export.zip", _archive(FILES, "Basic_LinkedInDataExport/"))])
    background = found["background"]
    assert found["target_job_title"] == "Vendeuse"
    assert background["headline"] == "Vendeuse conseil"
    assert background["summary"] == "J'aime le contact.\nTrès, très."
    assert background["links"] == {"linkedin": "", "github": "https://github.com/jeanne", "portfolio": "https://jeanne.example"}
    assert background["experiences"] == [
        {"title": "Vendeuse", "company": "Atelier Nova", "city": "Lyon", "description": "Conseil et caisse", "start": "2021-03", "end": "", "current": True},
        {"title": "Employée de vente", "company": "Boulangerie Paul", "city": "", "description": "", "start": "2018", "end": "2021-02", "current": False},
    ]
    assert (background["education"][0]["level"], background["education"][0]["end"]) == ("bac2", "2018")
    assert [skill["name"] for skill in background["skills"]] == ["Vente", "Caisse"]
    assert background["languages"] == [{"name": "Anglais", "level": "B2"}, {"name": "Français", "level": "native"}]
    assert background["certifications"] == [{"name": "SST", "issuer": "INRS", "year": "2022"}]
    assert background["volunteering"][0]["organisation"] == "Croix-Rouge"
    # Nothing of the messages nor of the contacts.
    assert "SECRET" not in str(found)


@pytest.mark.parametrize("written,month", [("Jan 2020", "2020-01"), ("juil. 2019", "2019-07"), ("Août 2021", "2021-08"), ("2017", "2017"), ("", "")])
def test_dates(written, month):
    assert _month(written) == month


def test_some_files_only():
    found = read_linkedin([("Positions (1).csv", FILES["Positions.csv"].encode()), ("mes langues.csv", FILES["Languages.csv"].encode())])
    assert len(found["background"]["experiences"]) == 2
    assert len(found["background"]["languages"]) == 2


@pytest.mark.parametrize("name,data", [("a.zip", b"PK\x03\x04broken"), ("photo.png", b"\x89PNG\r\n"), ("x.zip", _archive({"messages.csv": FILES["messages.csv"]}))])
def test_nothing_to_read(name, data):
    with pytest.raises(CompanyError):
        read_linkedin([(name, data)])


def test_a_file_that_swells_is_left_out(monkeypatch):
    monkeypatch.setattr(linkedin_import, "MAX_CSV", 1000)
    archive = _archive({"Positions.csv": FILES["Positions.csv"], "Skills.csv": "Name\n" + "a" * 5000})
    background = read_linkedin([("x.zip", archive)])["background"]
    assert background["experiences"] and not background["skills"]


def test_route_saves_nothing(client, candidate):  # noqa: F811
    files = [("files", ("export.zip", _archive(FILES), "application/zip"))]
    answer = client.post("/me/background/from-linkedin", files=files, headers=candidate.headers)
    assert answer.status_code == 200, answer.text
    assert answer.json()["background"]["headline"] == "Vendeuse conseil"
    assert candidate("GET", "/users/me")["background"]["headline"] == ""
    assert client.post("/me/background/from-linkedin", files=[("files", ("a.csv", b"a,b"))], headers=candidate.headers).status_code == 400
