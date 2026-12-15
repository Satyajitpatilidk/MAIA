"""Post verification must cover all copy, use authorized text and recheck fixes."""
import pytest
from fastapi import HTTPException

from app.modules.companies import claim_review as review
from app.modules.companies import post_recommendations as posts


SOURCES = {
    "S1": dict(group="Company profile", label="description", own=True, text="Inventory tracking for factories."),
    "S2": dict(group="Competitor pages", label="Rival", own=False, text="Sales doubled."),
    "S3": dict(group="Company profile", label="description", own=True, text="Unselected detail."),
}


def draft(text):
    return dict({key:key for key in posts.FIELDS}, hook="Ready to count?", caption=text,
                cta="Share a tip.", source_ids=["S1","S2"])


def mock_result(data, status, quote="", ref="", replacement=""):
    return [dict(id=key, checks=[
        dict(id=line, status=status if line.startswith("caption") else "OPINION",
             quote=quote, source_id=ref, reason="Reviewed.", replacement=replacement if status != "OPINION" else "")
        for line in value["sentences"]]) for key,value in data["drafts"].items()]


@pytest.mark.parametrize("status",["PARTIAL","UNSUPPORTED"])
def test_correction_is_reviewed_again(monkeypatch, status):
    calls = []
    def model(prompt, data, *, schema):
        assert list(data["sources"]) == ["S1"]
        calls.append(data)
        if len(calls) == 1:
            return mock_result(data, status, replacement="Check inventory counts.")
        assert data["drafts"]["D0"]["sentences"]["caption-0"]["text"] == "Check inventory counts."
        return mock_result(data, "OPINION")
    monkeypatch.setattr(review,"gemini",model)
    idea = review.verify([draft("Inventory always balances.")], SOURCES, "Test", lambda:None)[0]
    assert len(calls)==2 and idea["caption"]=="Check inventory counts."
    assert idea["corrections"][0]["status"] == status
    assert len(idea["claims"])==3
    assert not posts.check_draft(idea,SOURCES)
    idea["caption"]="Different copy."
    assert posts.check_draft(idea,SOURCES)


@pytest.mark.parametrize("status,quote,ref",[
    ("VERIFIED","Sales doubled.","S2"), ("VERIFIED","Invented.","S1"),
    ("VERIFIED","Unselected detail.","S3"), ("OPINION","",""),
])
def test_cannot_launder_an_outcome(monkeypatch,status,quote,ref):
    monkeypatch.setattr(review,"gemini",lambda _,data,**kwargs: mock_result(data,status,quote,ref))
    with pytest.raises(HTTPException) as err:
        review.verify([draft("Sales doubled.")],SOURCES,"Test",lambda:None)
    assert err.value.status_code==422


def test_partial_second_pass_is_never_saved(monkeypatch):
    calls=[]
    def model(_,data,**kwargs):
        calls.append(data)
        return mock_result(data,"PARTIAL",replacement="Ask a question.")
    monkeypatch.setattr(review,"gemini",model)
    with pytest.raises(HTTPException) as err:
        review.verify([draft("Stock moves fast.")],SOURCES,"Test",lambda:None)
    assert err.value.status_code == 422 and len(calls)==2


@pytest.mark.parametrize("mode",["missing","duplicate","wrong","malformed"])
def test_no_silent_pass_on_incomplete_verdicts(monkeypatch,mode):
    def model(_,data,**kwargs):
        result=mock_result(data,"OPINION")
        checks=result[0]["checks"]
        if mode=="missing":
            checks.pop()
        elif mode=="duplicate":
            checks.append(checks[0])
        elif mode=="wrong":
            checks[0]["id"]="unknown"
        else:
            checks[0]["status"]="MAYBE"
        return result
    monkeypatch.setattr(review,"gemini",model)
    with pytest.raises(HTTPException) as err:
        review.verify([draft("Try a checklist.")],SOURCES,"Test",lambda:None)
    assert err.value.status_code==503
