from pydantic import BaseModel


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UploadRequest(BaseModel):
    title: str
    content_b64: str
    scope: str = "private"


class DocumentView(BaseModel):
    id: str
    tenant_id: str
    owner_id: str
    title: str
    scope: str
