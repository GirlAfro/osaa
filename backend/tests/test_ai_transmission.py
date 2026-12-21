import json
import re
from io import BytesIO

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.config import settings
from app.models import AIAnalysis
from app.services import ai
from conftest import login_headers
from test_ai_analysis import prepare_background, request_analysis, setup_analysis_data
from test_chat import chat


MARKER = "SyntheticReceiptOrchid"
MODES = ("analysis", "chat", "draft_workpaper")


def receipt_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=200)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    line = f"{MARKER} {'4' + '1' * 15}"
    stream.set_data(f"BT /F1 12 Tf 20 100 Td ({line}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def uploaded_receipt(client, db_session, lead_assessor, monkeypatch, tmp_path):
    prepare_background(monkeypatch, db_session)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    engagement, criterion, _ = setup_analysis_data(db_session, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    path = f"/api/engagements/{engagement.id}/evidence"
    response = client.post(path, headers=headers,
                           files={"file": ("receipt.pdf", receipt_pdf(), "application/pdf")})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SANITISATION_PENDING"
    correct_text = body["pages"][0]["text"].strip() == f"{MARKER} [PAN_REDACTED]"
    assert correct_text
    decision = f"{path}/{body['id']}/sanitisation"
    return engagement.id, criterion.id, body["id"], decision, headers


@pytest.fixture
def provider_checks(uploaded_receipt, monkeypatch, mode):
    # AI-11: intercept serialised HTTP requests without retaining payloads or headers.
    checks = []

    def intercept(self, request):
        body = json.loads(request.read())
        prompt = next(item["content"] for item in body["messages"] if item["role"] == "user")
        digits = re.sub(r"\D", "", json.dumps(body))
        checks.append({
            "receipt_present": f"{MARKER} [PAN_REDACTED]" in prompt,
            "original_absent": ("4" + "1" * 15) not in digits,
        })
        if mode == "draft_workpaper":
            answer = json.dumps({
                "procedures": [], "narrative": "Receipt examined for the selected control.",
                "suggested_result": "NOT_TESTED", "justification": "", "gaps": [],
            })
        elif mode == "chat":
            answer = "Receipt reviewed."
        else:
            answer = ai._mock_answer(prompt)
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", intercept)
    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "ai_base_url", "https://provider.invalid/v1")
    monkeypatch.setattr(settings, "ai_api_key", "offline-test-only")
    return checks


def send_receipt(client, lead, receipt, mode):
    engagement_id, criterion_id, evidence_id, _, _ = receipt
    if mode == "analysis":
        return request_analysis(client, lead, engagement_id, criterion_id, [evidence_id])
    return chat(client, lead, engagement_id, mode=mode, criterion_id=criterion_id,
                evidence_ids=[evidence_id])


@pytest.mark.parametrize("mode", MODES)
def test_approved_receipt_sent_sanitised_once(
    client, db_session, lead_assessor, uploaded_receipt, provider_checks, mode
):
    _, _, _, decision, headers = uploaded_receipt
    approval = client.post(decision + "/approve", headers=headers, json={})
    assert approval.status_code == 200
    assert approval.json()["status"] == "SANITISATION_APPROVED"
    response = send_receipt(client, lead_assessor, uploaded_receipt, mode)
    assert provider_checks == [{"receipt_present": True, "original_absent": True}]
    if mode == "analysis":
        assert response.status_code == 202
        analysis = db_session.get(AIAnalysis, response.json()["id"])
        db_session.refresh(analysis)
        assert analysis.status == "COMPLETED"
    else:
        assert response.status_code == 200
        if mode == "draft_workpaper":
            assert response.json()["draft"] is not None


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("decision_state", ["pending", "rejected"])
def test_unapproved_receipt_never_sent(
    client, lead_assessor, uploaded_receipt, provider_checks, mode, decision_state
):
    _, _, _, decision, headers = uploaded_receipt
    if decision_state == "rejected":
        rejection = client.post(decision + "/reject", headers=headers,
                                json={"comment": "Review incomplete"})
        assert rejection.status_code == 200
        assert rejection.json()["status"] == "SANITISATION_REJECTED"
    response = send_receipt(client, lead_assessor, uploaded_receipt, mode)
    assert response.status_code == 409
    assert provider_checks == []
