import pytest
from httpx import AsyncClient
from app.main import app

@pytest.mark.asyncio
async def test_create_camera():
    async with AsyncClient(app=app, base_url="http://test") as ac:
        response = await ac.post("/api/v1/cameras/", json={
            "name": "Test Cam",
            "rtsp_url": "rtsp://test",
            "location": "Front"
        })
    assert response.status_code == 200
    assert response.json()["name"] == "Test Cam"

@pytest.mark.asyncio
async def test_create_zone():
    async with AsyncClient(app=app, base_url="http://test") as ac:
        # Create Cam first
        cam = await ac.post("/api/v1/cameras/", json={"name": "ZoneCam", "rtsp_url": "rtsp://z"})
        cam_id = cam.json()["id"]
        
        response = await ac.post("/api/v1/zones/", json={
            "camera_id": cam_id,
            "name": "Danger Zone",
            "polygon": [[0,0], [1,0], [1,1], [0,1]],
            "type": "intrusion"
        })
    assert response.status_code == 200
    assert response.json()["type"] == "intrusion"
