"""Add isolated hybrid endpoints without replacing existing TV1 API routes."""
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field


class HybridCommitRequest(BaseModel):
    campaign_id: str = Field(..., pattern=r"^C[0-9]{3,}$")
    fingerprint: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    expected_score: int = Field(..., ge=0, le=100)
    confirmed: bool = False
    acknowledge_limitations: bool = False


def install_hybrid_endpoints(app, state, here):
    from hybrid_pipeline import preview, commit

    @app.get("/blockchain/hybrid-preview/{campaign_id}")
    def hybrid_preview(campaign_id: str):
        try:
            return preview(campaign_id, state, here)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Hybrid preview failed: " + str(exc)) from exc

    @app.post("/blockchain/hybrid-commit")
    def hybrid_commit(body: HybridCommitRequest, request: Request):
        # An extra local-frontend-only check; NOT a production authentication mechanism.
        allowed_origins = ("http://127.0.0.1:5500", "http://localhost:5500")
        origin = request.headers.get("origin", "")
        if origin not in allowed_origins:
            raise HTTPException(status_code=403, detail="Use local web on port 5500")
        try:
            return commit(
                body.campaign_id, body.fingerprint, body.expected_score,
                body.confirmed, body.acknowledge_limitations, state, here,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Oracle hybrid commit failed: " + str(exc)) from exc
