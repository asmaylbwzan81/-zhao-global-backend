"""
Step 3: CJClient against mocked HTTP (respx) — proves the client builds the
exact documented request shape (URL, header, body/params) and parses the
exact documented response shape, with no real network call and no real
CJ_API_KEY needed.

Endpoints mocked here are taken from CJdropshipping's own docs:
https://developers.cjdropshipping.com/en/api/api2/api/auth.html
https://developers.cjdropshipping.com/en/api/api2/api/product.html
"""
import pytest
import respx
from httpx import Response

from app.suppliers.cjdropshipping import CJClient, CJApiError

BASE = "https://developers.cjdropshipping.com/api2.0/v1"


@pytest.mark.asyncio
@respx.mock
async def test_access_token_is_requested_with_api_key_in_body():
    auth_route = respx.post(f"{BASE}/authentication/getAccessToken").mock(
        return_value=Response(200, json={
            "result": True,
            "data": {"accessToken": "tok-123", "refreshToken": "ref-456"},
        })
    )
    search_route = respx.get(f"{BASE}/product/listV2").mock(
        return_value=Response(200, json={"result": True, "data": {"content": []}})
    )

    client = CJClient(api_key="test-key")
    await client.search_products("hoodie")

    assert auth_route.called
    sent_body = auth_route.calls[0].request.content
    assert b'"apiKey"' in sent_body
    assert b"test-key" in sent_body

    assert search_route.called
    sent_headers = search_route.calls[0].request.headers
    assert sent_headers["CJ-Access-Token"] == "tok-123"


@pytest.mark.asyncio
@respx.mock
async def test_search_products_parses_documented_response_shape():
    respx.post(f"{BASE}/authentication/getAccessToken").mock(
        return_value=Response(200, json={"result": True, "data": {"accessToken": "tok-123"}})
    )
    respx.get(f"{BASE}/product/listV2").mock(
        return_value=Response(200, json={
            "result": True,
            "data": {
                "content": [{
                    "productList": [{
                        "id": "P1",
                        "sku": "SKU-1",
                        "nameEn": "Test Hoodie",
                        "bigImage": "https://example.com/img.jpg",
                        "sellPrice": "9.99",
                        "categoryId": "C1",
                    }],
                }],
            },
        })
    )

    client = CJClient(api_key="test-key")
    results = await client.search_products("hoodie")

    assert len(results) == 1
    assert results[0].pid == "P1"
    assert results[0].sku == "SKU-1"
    assert results[0].name_en == "Test Hoodie"
    assert results[0].sell_price == "9.99"


@pytest.mark.asyncio
@respx.mock
async def test_auth_failure_raises_cj_api_error_not_a_crash():
    respx.post(f"{BASE}/authentication/getAccessToken").mock(
        return_value=Response(200, json={"result": False, "message": "Invalid apiKey"})
    )

    client = CJClient(api_key="wrong-key")
    with pytest.raises(CJApiError, match="Invalid apiKey"):
        await client.search_products("hoodie")


@pytest.mark.asyncio
async def test_missing_api_key_raises_a_clear_error_before_any_request():
    client = CJClient(api_key=None)
    with pytest.raises(CJApiError, match="No CJ_API_KEY configured"):
        await client.search_products("hoodie")


@pytest.mark.asyncio
@respx.mock
async def test_product_details_parses_documented_response_shape():
    respx.post(f"{BASE}/authentication/getAccessToken").mock(
        return_value=Response(200, json={"result": True, "data": {"accessToken": "tok-123"}})
    )
    respx.get(f"{BASE}/product/query").mock(
        return_value=Response(200, json={
            "result": True,
            "data": {
                "pid": "P1",
                "productSku": "SKU-1",
                "productNameEn": "Test Hoodie",
                "description": "A warm hoodie",
                "productImageSet": ["https://example.com/a.jpg", "https://example.com/b.jpg"],
                "sellPrice": "9.99",
                "categoryName": "Hoodies",
            },
        })
    )

    client = CJClient(api_key="test-key")
    detail = await client.get_product_details("P1")

    assert detail.pid == "P1"
    assert detail.description == "A warm hoodie"
    assert len(detail.images) == 2
    assert detail.category_name == "Hoodies"
