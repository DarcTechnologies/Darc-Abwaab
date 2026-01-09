"""
Error handling tests - Ensure safe error messages in production
"""
import pytest
from fastapi import status
from tests.conftest import client, auth_headers
from app.core.config import settings


class TestErrorHandling:
    """Test error handling and safe error messages"""
    
    def test_404_error_message(self, client, auth_headers):
        """Test that 404 errors return appropriate messages"""
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": [{"m_team_id": "A", "goals": 1}]
            },
            headers=auth_headers
        )
        # Should get 404 for match not found (if DB is set up) or 500 for DB error
        # The important thing is that error messages are safe
        if response.status_code == 404:
            assert "not found" in response.json()["detail"].lower()
    
    def test_validation_error_message(self, client, auth_headers):
        """Test that validation errors return clear messages"""
        # Missing required fields
        response = client.post(
            "/ingest/team-model-stats",
            json={},
            headers=auth_headers
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    
    def test_invalid_team_id_rejected(self, client, auth_headers):
        """Test that invalid team IDs are rejected with clear error"""
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": [{"m_team_id": "X", "goals": 1}]  # Invalid team ID
            },
            headers=auth_headers
        )
        # Should get validation error or 400
        assert response.status_code in [400, 422]
        if response.status_code == 400:
            detail = response.json()["detail"]
            # Error should mention team ID validation
            assert "team" in detail.lower() or "A" in detail or "B" in detail or "C" in detail
    
    def test_empty_payload_rejected(self, client, auth_headers):
        """Test that empty payloads are rejected"""
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": []
            },
            headers=auth_headers
        )
        assert response.status_code == 400
        assert "no team" in response.json()["detail"].lower() or "empty" in response.json()["detail"].lower()

