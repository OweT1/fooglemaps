from pydantic import BaseModel

class UpdateNotifications(BaseModel):
    notify_enabled: bool