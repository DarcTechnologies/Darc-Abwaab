"""
Security tests - Authentication and authorization
"""
import pytest
from fastapi import status
from tests.conftest import client, auth_headers


class TestAuthentication:
    """Test authentication requirements on protected endpoints"""
    
    def test_team_model_stats_requires_auth(self, client):
        """Test that team model stats endpoint requires authentication"""
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": [{"m_team_id": "A", "goals": 1}]
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "API key" in response.json()["detail"].lower()
    
    def test_team_model_stats_with_valid_auth(self, client, auth_headers):
        """Test that team model stats endpoint accepts valid API key"""
        # This will fail with 404 (match not found) or 500 (DB error), but not 401
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": [{"m_team_id": "A", "goals": 1}]
            },
            headers=auth_headers
        )
        # Should not be 401 (unauthorized)
        assert response.status_code != status.HTTP_401_UNAUTHORIZED
    
    def test_match_goals_requires_auth(self, client):
        """Test that match goals endpoint requires authentication"""
        response = client.post(
            "/ingest/match-goals",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "goals": []
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    def test_player_mapping_requires_auth(self, client):
        """Test that player mapping endpoint requires authentication"""
        response = client.post(
            "/mapping/player",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "m_team_id": "A",
                "m_player_id": 1,
                "c_player_id": "00000000-0000-0000-0000-000000000000"
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    def test_team_mapping_requires_auth(self, client):
        """Test that team mapping endpoint requires authentication"""
        response = client.post(
            "/mapping/team",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "m_team_id": "A",
                "c_team_id": "00000000-0000-0000-0000-000000000000"
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    def test_heatmaps_upload_requires_auth(self, client):
        """Test that heatmaps upload endpoints require authentication"""
        # Test player possession
        response = client.post(
            "/heatmaps/player/possession",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "team": "A",
                "players": {}
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        
        # Test player movement
        response = client.post(
            "/heatmaps/player/movement",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "team": "A",
                "players": {}
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        
        # Test team possession
        response = client.post(
            "/heatmaps/team/possession",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "team": "A",
                "url": "https://example.com/image.png"
            }
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    def test_goals_extract_requires_auth(self, client):
        """Test that goals extract endpoint requires authentication"""
        response = client.post(
            "/goals/extract/00000000-0000-0000-0000-000000000000"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    def test_invalid_api_key_rejected(self, client):
        """Test that invalid API key is rejected"""
        response = client.post(
            "/ingest/team-model-stats",
            json={
                "match_id": "00000000-0000-0000-0000-000000000000",
                "teams": [{"m_team_id": "A", "goals": 1}]
            },
            headers={"X-API-Key": "invalid-key"}
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "invalid" in response.json()["detail"].lower()

