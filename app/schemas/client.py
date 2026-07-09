# app/schemas/client.py

from pydantic import BaseModel


class ClientCreate(BaseModel):
    company_id: int
    company_name: str
    contact_person: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None


class ClientResponse(BaseModel):
    id: int
    company_id: int
    company_name: str
    contact_person: str | None
    phone: str | None
    email: str | None
    address: str | None

    model_config = {"from_attributes": True}
