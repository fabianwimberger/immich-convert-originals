"""Link a dry run to the real run created from it."""

from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PreviewApplication(Base):
    """One applied dry run maps to one real run; the primary key prevents
    two concurrent requests from queueing duplicate destructive runs."""

    __tablename__ = "preview_applications"

    source_run_id: Mapped[int] = mapped_column(primary_key=True)
    target_run_id: Mapped[int] = mapped_column(nullable=False)
