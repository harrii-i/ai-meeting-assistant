from typing import Annotated

from fastapi import Depends

from app.api.dependencies.database import DbSession
from app.integrations.storage import StorageBackend, get_storage
from app.services.auth import AuthService
from app.services.meeting import MeetingService
from app.services.processing import ProcessingService
from app.services.recording import RecordingService
from app.services.transcript import TranscriptService
from app.services.user import UserService

Storage = Annotated[StorageBackend, Depends(get_storage)]


def get_auth_service(session: DbSession) -> AuthService:
    return AuthService(session)


def get_user_service(session: DbSession) -> UserService:
    return UserService(session)


def get_meeting_service(session: DbSession, storage: Storage) -> MeetingService:
    return MeetingService(session, storage)


def get_processing_service(session: DbSession) -> ProcessingService:
    return ProcessingService(session)


def get_transcript_service(session: DbSession, storage: Storage) -> TranscriptService:
    return TranscriptService(session, storage)


def get_recording_service(session: DbSession, storage: Storage) -> RecordingService:
    return RecordingService(session, storage)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
MeetingServiceDep = Annotated[MeetingService, Depends(get_meeting_service)]
RecordingServiceDep = Annotated[RecordingService, Depends(get_recording_service)]
ProcessingServiceDep = Annotated[ProcessingService, Depends(get_processing_service)]
TranscriptServiceDep = Annotated[TranscriptService, Depends(get_transcript_service)]
