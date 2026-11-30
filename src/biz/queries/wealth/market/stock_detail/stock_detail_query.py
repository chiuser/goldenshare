from __future__ import annotations

from sqlalchemy.orm import Session

from src.foundation.clients.reference_data import SecurityReferenceRow, local_reference_data
from src.foundation.models.core_serving.security_serving import Security


class StockDetailQuery:
    """Read stock detail facts from the current serving tables."""

    def load_security(
        self, session: Session, *, ts_code: str, timeout_seconds: float | None = None,
    ) -> Security | SecurityReferenceRow | None:
        reference = local_reference_data(session)
        if reference is not None:
            return reference.security.get(ts_code=ts_code, timeout_seconds=timeout_seconds)
        return session.get(Security, ts_code)
