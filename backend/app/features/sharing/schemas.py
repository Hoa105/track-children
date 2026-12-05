from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

AccessLevel = Literal["none", "view", "edit"]
PermissionScope = Literal[
    "growth", "assessment", "vaccination", "teething", "diary", "activities"
]
SharingRelationship = Literal[
    "father", "mother", "paternal_grandfather", "paternal_grandmother",
    "maternal_grandfather", "maternal_grandmother", "sibling", "relative",
    "caregiver", "nanny", "other_guardian",
]


class PermissionUpdate(BaseModel):
    permissions: dict[PermissionScope, AccessLevel]


class InvitationCreate(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=16)
    relationship: SharingRelationship
    permissions: dict[PermissionScope, AccessLevel]

    @field_validator("permissions")
    @classmethod
    def require_access(cls, permissions: dict[PermissionScope, AccessLevel]):
        if not any(level in ("view", "edit") for level in permissions.values()):
            raise ValueError("Cấp quyền xem hoặc sửa cho ít nhất một mục")
        return permissions

    @model_validator(mode="after")
    def one_contact(self):
        if (self.email is None) == (self.phone is None):
            raise ValueError("Provide exactly one of email or phone")
        if self.email is not None:
            self.email = self.email.strip().lower()
        if self.phone is not None:
            phone = "".join(ch for ch in self.phone if ch.isdigit() or ch == "+")
            self.phone = "+84" + phone[1:] if phone.startswith("0") else phone
        return self
