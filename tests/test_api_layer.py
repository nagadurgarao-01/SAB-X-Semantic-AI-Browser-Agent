import pytest
from sab.api_layer import APILayer, InterceptedRequest


def _make_request(url, method="GET", resource_type="xhr", status=200, body="{}"):
    return InterceptedRequest(
        url=url,
        method=method,
        resource_type=resource_type,
        headers={},
        post_data=None,
        response_status=status,
        response_body=body,
    )


class TestFilterApiRequests:
    def test_keeps_xhr_fetch(self):
        layer = APILayer()
        reqs = [
            _make_request("https://api.example.com/data", resource_type="xhr"),
            _make_request("https://api.example.com/items", resource_type="fetch"),
        ]
        filtered = layer.filter_api_requests(reqs)
        assert len(filtered) == 2

    def test_filters_static_assets(self):
        layer = APILayer()
        reqs = [
            _make_request("https://cdn.example.com/style.css", resource_type="xhr"),
            _make_request("https://example.com/logo.png", resource_type="xhr"),
        ]
        filtered = layer.filter_api_requests(reqs)
        assert len(filtered) == 0

    def test_filters_non_xhr(self):
        layer = APILayer()
        reqs = [
            _make_request("https://api.example.com/data", resource_type="document"),
            _make_request("https://api.example.com/data", resource_type="stylesheet"),
        ]
        filtered = layer.filter_api_requests(reqs)
        assert len(filtered) == 0

    def test_filters_tracking(self):
        layer = APILayer()
        reqs = [
            _make_request("https://google-analytics.com/collect", resource_type="xhr"),
            _make_request("https://www.facebook.com/tr/pixel", resource_type="xhr"),
        ]
        filtered = layer.filter_api_requests(reqs)
        assert len(filtered) == 0


class TestFindShortcut:
    def test_finds_matching_api(self):
        layer = APILayer()
        reqs = [
            _make_request(
                "https://api.shop.com/v1/search?q=RTX+4090",
                resource_type="fetch",
                body='{"results": [{"name": "RTX 4090 GPU", "price": 1599}]}',
            ),
        ]
        result = layer.find_shortcut("Search for RTX 4090 products", reqs)
        assert result is not None
        assert "search" in result.url.lower()

    def test_no_match_returns_none(self):
        layer = APILayer()
        reqs = [
            _make_request("https://api.shop.com/v1/auth/session", resource_type="xhr"),
        ]
        result = layer.find_shortcut("Find cheap headphones", reqs)
        assert result is None

    def test_empty_intercepted(self):
        layer = APILayer()
        result = layer.find_shortcut("Buy a laptop", [])
        assert result is None


class TestExecuteDirectCall:
    def test_returns_none_on_unsupported_method(self):
        layer = APILayer()
        req = _make_request("https://api.example.com/data", method="DELETE")
        result = layer.execute_direct_call(req, {})
        assert result is None
