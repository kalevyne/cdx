from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime, utcnow


class SetupValue(Base):
    """A deployment setting chosen on the setup page instead of in an
    environment variable (app/services/setup_values.py). The environment
    variable of the same name, when set, always wins."""

    __tablename__ = "setup_values"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow
    )
