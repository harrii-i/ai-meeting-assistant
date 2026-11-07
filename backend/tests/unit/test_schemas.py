"""Request-schema rules: normalization, password policy, protected fields, list parameters."""

import pytest
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest
from app.schemas.common import Page, PageParams
from app.schemas.meeting import MeetingCreate, MeetingListParams, MeetingSortField, MeetingUpdate, SortOrder
from app.schemas.user import UserUpdate


def test_register_normalizes_email_and_name() -> None:
    req = RegisterRequest(email="  Ada@Example.COM ", password="Analytical1", full_name="  Ada  ")
    assert req.email == "ada@example.com"
    assert req.full_name == "Ada"


@pytest.mark.parametrize(
    "password",
    ["short1", "lettersonly", "12345678", " Padded123", "Padded123 ", "a1" * 65],
    ids=["too-short", "no-digit", "no-letter", "leading-space", "trailing-space", "too-long"],
)
def test_weak_passwords_are_rejected(password: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="a@example.com", password=password, full_name="A")


def test_unicode_and_long_passwords_within_limit_are_accepted() -> None:
    RegisterRequest(email="a@example.com", password="pässwörd-ñ1" + "x" * 100, full_name="A")


@pytest.mark.parametrize("field", ["id", "email", "is_active", "password_hash", "created_at"])
def test_user_update_rejects_protected_fields(field: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        UserUpdate.model_validate({field: "x"})


def test_user_update_rejects_null_name() -> None:
    with pytest.raises(ValidationError):
        UserUpdate.model_validate({"full_name": None})


@pytest.mark.parametrize("value", ["auto", "AUTO", " auto ", "", None])
def test_language_auto_means_detect(value: str | None) -> None:
    assert MeetingCreate(title="t", language=value).language is None


def test_language_code_is_validated() -> None:
    assert MeetingCreate(title="t", language="en-US").language == "en-US"
    with pytest.raises(ValidationError):
        MeetingCreate(title="t", language="English")


@pytest.mark.parametrize(
    "field", ["status", "user_id", "original_file_path", "processed_audio_path", "file_size", "completed_at"]
)
def test_meeting_update_rejects_system_managed_fields(field: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        MeetingUpdate.model_validate({field: "x"})


def test_list_params_defaults_and_validation() -> None:
    params = MeetingListParams()
    assert (params.page, params.page_size) == (1, 20)
    assert params.sort_by is MeetingSortField.CREATED_AT and params.sort_order is SortOrder.DESC
    for bad in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"sort_by": "status"}, {"sort_order": "up"}):
        with pytest.raises(ValidationError):
            MeetingListParams.model_validate(bad)


def test_page_math() -> None:
    params = PageParams(page=3, page_size=10)
    assert params.offset == 20
    page = Page[int].build([1, 2], total=22, params=params)
    assert page.pages == 3
    assert Page[int].build([], total=0, params=params).pages == 0
