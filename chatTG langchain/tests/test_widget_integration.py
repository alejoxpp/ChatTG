"""Pruebas de integración del widget embebible ChatTG y CORS."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_widget_js_serves_200_javascript():
    """GET /static/widget/chattg-widget.js responde 200 OK con Content-Type javascript."""
    response = client.get("/static/widget/chattg-widget.js")
    assert response.status_code == 200
    content_type = response.headers.get("content-type", "")
    assert "javascript" in content_type
    assert "charset=utf-8" in content_type
    assert b"attachShadow" in response.content
    assert b"/api/v1/chat/messages" in response.content or b"data-api-url" in response.content


def test_demo_view_includes_widget_script():
    """GET / responde 200 OK e incluye el <script> del widget."""
    response = client.get("/")
    assert response.status_code == 200
    body = response.text
    assert 'chattg-widget.js' in body
    assert 'data-tenant-id="giron"' in body
    assert 'data-show-diagnostics="false"' in body


def test_cors_options_transitodegiron():
    """OPTIONS /api/v1/chat/messages con Origin de Girón devuelve CORS válido."""
    response = client.options(
        "/api/v1/chat/messages",
        headers={
            "Origin": "https://transitodegiron.com.co",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "https://transitodegiron.com.co"
    assert "POST" in response.headers.get("access-control-allow-methods", "")


def test_cors_options_www_transitodegiron():
    """OPTIONS con Origin https://www.transitodegiron.com.co devuelve CORS válido."""
    response = client.options(
        "/api/v1/chat/messages",
        headers={
            "Origin": "https://www.transitodegiron.com.co",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "https://www.transitodegiron.com.co"


def test_cors_origin_not_allowed_is_refused():
    """Un origen no permitido no recibe cabecera CORS para ese origen."""
    response = client.options(
        "/api/v1/chat/messages",
        headers={
            "Origin": "https://sitio-malicious.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.headers.get("access-control-allow-origin") != "https://sitio-malicious.example.com"
