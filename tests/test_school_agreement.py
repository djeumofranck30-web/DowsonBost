"""The Word agreement of a school: its blanks are found and filled in, and nothing else in it changes."""

from __future__ import annotations

import io
import json
import re
import zipfile

import pytest

from services import school_agreements
from services.word_blanks import UnreadableDocument, fill_blanks, find_blanks, text_of
from tests.test_company_api import Session, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_schools import SCHOOL, school  # noqa: F401 - fixture

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:w14="urn:w14" mc:Ignorable="w14"'


def run(text, style=""):
    return f'<w:r>{style}<w:t xml:space="preserve">{text}</w:t></w:r>'


def line(*texts):
    return f"<w:p>{''.join(text if text.startswith('<') else run(text) for text in texts)}</w:p>"


def table(*rows):
    cells = lambda row: "".join(f"<w:tc>{line(cell) if cell else '<w:p/>'}</w:tc>" for cell in row)  # noqa: E731
    return f"<w:tbl>{''.join(f'<w:tr>{cells(row)}</w:tr>' for row in rows)}</w:tbl>"


def docx(*body, more=None):
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", f"<?xml version=\"1.0\" encoding=\"UTF-8\"?><w:document {W} {MC}><w:body>{''.join(body)}</w:body></w:document>")
        for name, content in (more or {}).items():
            archive.writestr(name, content)
    return file.getvalue()


MODEL = docx(
    line("Convention de stage du Lycée Ampère"),
    line("L'entreprise", " ………………………, SIRET ______________, représentée par ................"),
    table(["L'élève stagiaire"], ["Nom", "", "Prénom", ""], ["Né(e) le", "", "N° Pronote", ""]),
    line("Missions confiées : ……………………"),
    line("………………………………………"),
    line("Du …/…/… au …/…/20.., soit ____ heures par semaine."),
    line("Référent : [nom de l'enseignant référent]. Repas, transport... rien d'autre (voir l'article 3)."),
    line("Fait à ", "<w:r><w:tab/></w:r>"),
    table(["Signature de l'élève", "Cachet de l'entreprise"], ["", ""]),
    more={"word/footer1.xml": f"<w:ftr {W}>{line('Stagiaire : ……………')}</w:ftr>", "word/media/logo.png": b"\x89PNG logo"},
)
FIELDS = [
    "company", "company_number", "company_person", "student_last_name", "student_first_name", "born_on", "", "missions",
    "starts_on", "ends_on", "weekly_hours", "teacher", "signed_place", "", "", "student_name",
]


def answered(data, answers):
    blanks = find_blanks(data)
    return fill_blanks(data, [(blank["places"], answers.get(number, "")) for number, blank in enumerate(blanks)])


def test_the_blanks_are_found_and_recognised_without_the_ai():
    blanks = find_blanks(MODEL)
    assert school_agreements.guess_fields(blanks) == FIELDS
    assert len(blanks[7]["places"]) == 2  # two lines of dots, one answer
    assert blanks[3]["section"] == "L'élève stagiaire"


def test_only_the_blanks_change():
    filled = answered(MODEL, {number: f"<R&{number}>" for number in range(16)})
    before, after = text_of(MODEL), text_of(filled)
    assert after[1] == "L'entreprise <R&0>, SIRET <R&1>, représentée par <R&2>"
    assert "Du <R&8> au <R&9>, soit <R&10> heures par semaine." in after
    assert "Référent : <R&11>. Repas, transport... rien d'autre (voir l'article 3)." in after
    assert after[-1] == "Stagiaire : <R&15>"
    # Without the answers and the dots, the same words in the same order.
    bare = lambda lines: re.sub(r"<R&\d+>|\[nom[^]]*\]|[\s._…/]|20(?=,soit)", "", "".join(lines))  # noqa: E731
    assert bare(before).replace("20,soit", ",soit") == bare(after)
    old, new = (zipfile.ZipFile(io.BytesIO(data)) for data in (MODEL, filled))
    assert old.namelist() == new.namelist() and new.read("word/media/logo.png") == b"\x89PNG logo"
    assert b'mc:Ignorable="w14"' in new.read("word/document.xml")


def test_without_an_answer_the_document_stays_the_same():
    old, new = (zipfile.ZipFile(io.BytesIO(data)) for data in (MODEL, answered(MODEL, {})))
    assert all(old.read(name) == new.read(name) for name in old.namelist())


def test_a_blank_cut_in_pieces_keeps_the_letters_around_it():
    bold = "<w:rPr><w:b/></w:rPr>"
    data = docx(f"<w:p>{run('Tuteur : ...', bold)}{run('.....', '')}{run('..., joignable', '')}</w:p>")
    [blank] = find_blanks(data)
    filled = zipfile.ZipFile(io.BytesIO(answered(data, {0: "Léa\nVasseur"}))).read("word/document.xml").decode()
    assert blank["after"] == ", joignable"
    assert f'{bold}<w:t xml:space="preserve">Tuteur : Léa</w:t><w:br/><w:t xml:space="preserve">Vasseur</w:t></w:r>' in filled
    assert '<w:t xml:space="preserve">, joignable</w:t>' in filled


def test_a_text_box_is_filled_in_for_old_versions_of_word_too():
    box = f"<w:txbxContent>{line('Classe : ………')}</w:txbxContent>"
    data = docx(f"<w:p><w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r></w:p>")
    assert len(find_blanks(data)) == 1
    content = zipfile.ZipFile(io.BytesIO(answered(data, {0: "BTS"}))).read("word/document.xml").decode()
    assert content.count("Classe : BTS") == 2


def test_the_field_of_a_form_is_no_longer_an_example():
    data = docx(
        f"<w:p>{run('Nom : ')}<w:sdt><w:sdtPr><w:showingPlcHdr/></w:sdtPr><w:sdtContent>"
        f"{run('Cliquez ici pour entrer du texte.')}</w:sdtContent></w:sdt></w:p>"
    )
    content = zipfile.ZipFile(io.BytesIO(answered(data, {0: "Durand"}))).read("word/document.xml").decode()
    assert "Nom : " in content and ">Durand<" in content and "showingPlcHdr" not in content


@pytest.mark.parametrize("data", [
    b"%PDF-1.7", b"\xd0\xcf\x11\xe0 old .doc", b"PK\x03\x04 broken", docx("<w:p>"),
    docx(line("Nom : ……"), more={"word/vbaProject.bin": b"macro"}),
    docx(more={"word/header1.xml": f'<!DOCTYPE x [<!ENTITY a "b">]><w:hdr {W}/>'}),
])
def test_other_files_are_refused(data):
    with pytest.raises(UnreadableDocument):
        find_blanks(data)


# --- The routes -----------------------------------------------------------


@pytest.fixture()
def ai(monkeypatch):
    asked = []

    def answer(_system, user, **_):
        asked.append(user)
        return json.dumps({"7": "ask", "6": "none", "1": "company", "2": "<script>", "99": "company"})

    monkeypatch.setattr(school_agreements, "call_llm", answer)
    return asked


def send(session, data=MODEL, name="Convention 2026.docx", code=200):
    answer = session.client.post("/school/agreement", files={"file": (name, data)}, headers=session.headers)
    assert answer.status_code == code, answer.text
    return answer.json()


def choices(agreement):
    return [{key: blank[key] for key in ("id", "field", "label")} for blank in agreement["blanks"]]


def test_a_school_keeps_its_own_agreement(school, ai):  # noqa: F811
    assert school("GET", "/school/agreement")["agreement"] is None
    school("POST", "/school/agreement/document", {"values": {}}, code=404)
    agreement = send(school)["agreement"]
    assert agreement["by_ai"] and not agreement["checked"] and agreement["filename"] == "Convention 2026.docx"
    assert "places" not in agreement["blanks"][0]
    # The AI first, the words around when it says nothing usable; no signature to type.
    found = {blank["label"]: blank["field"] for blank in agreement["blanks"]}
    assert (found["Né(e) le"], found["N° Pronote"], found["SIRET"]) == ("", "ask", "company_number")
    assert not any("Signature" in label or "Cachet" in label for label in found)
    school("POST", "/school/agreement/document", {"values": {}}, code=400)  # not checked yet

    chosen = choices(agreement)
    chosen[5]["field"] = "born_on"
    body = {"updated_at": agreement["updated_at"], "blanks": chosen}
    school("PUT", "/school/agreement", {**body, "blanks": chosen[1:]}, code=409)
    school("PUT", "/school/agreement", {**body, "updated_at": "2020-01-01"}, code=409)
    school("PUT", "/school/agreement", {**body, "blanks": [*chosen[:6], {**chosen[6], "label": " "}, *chosen[7:]]}, code=400)
    school("PUT", "/school/agreement", {**body, "blanks": [{**chosen[0], "field": "password"}, *chosen[1:]]}, code=400)
    assert school("PUT", "/school/agreement", body)["agreement"]["checked"]

    values = {"company": "Menuiserie Vasseur", "student_first_name": "Zoé", "student_last_name": 'Du"rand', "born_on": "2009-03-02",
              "ask:N° Pronote": "A-12"}
    answer = school.client.post("/school/agreement/document", json={"values": values}, headers=school.headers)
    assert answer.headers["content-disposition"] == 'attachment; filename="convention-de-stage-zoe-du-rand.docx"'
    written = text_of(answer.content)
    assert {"Zoé", 'Du"rand', "02/03/2009", "A-12"} <= set(written)
    assert written[-1] == 'Stagiaire : Zoé Du"rand'
    assert "SIRET ______________" in written[1]  # no answer: to be written by hand
    school("POST", "/school/agreement/document", {"values": {"born_on": "hier"}}, code=400)

    assert school("DELETE", "/school/agreement") and school("GET", "/school/agreement")["agreement"] is None


def test_a_school_waiting_for_approval_can_try_and_the_others_cannot(client, company, candidate, ai):  # noqa: F811
    assert client.post("/auth/register-school", json=SCHOOL).status_code == 200
    waiting = Session(client, SCHOOL["email"])
    send(waiting)
    for other in (company, candidate):
        other("GET", "/school/agreement", code=403)
        send(other, code=403)


def test_without_the_ai_the_words_are_enough(school, monkeypatch):  # noqa: F811
    def down(*_, **__):
        raise RuntimeError("no key")

    monkeypatch.setattr(school_agreements, "call_llm", down)
    agreement = send(school)["agreement"]
    assert not agreement["by_ai"]
    assert [blank["field"] for blank in agreement["blanks"]] == [*FIELDS[:13], FIELDS[-1]]


def test_a_refused_file_leaves_the_former_one(school, ai):  # noqa: F811
    send(school)
    assert "Word" in send(school, b"%PDF-1.7", "convention.pdf", code=400)["detail"]
    send(school, docx(line("Un texte sans rien à remplir.")), code=400)
    assert school("GET", "/school/agreement")["agreement"]["filename"] == "Convention 2026.docx"
