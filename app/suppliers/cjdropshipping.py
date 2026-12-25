"""
CJdropshipping API client — Step 3.

Every endpoint and field name below is taken directly from CJdropshipping's
own published API docs (developers.cjdropshipping.com), not invented:
- Auth:            /en/api/api2/api/auth.html
- Product List v2: /en/api/api2/api/product.html  (listV2)
- Product Details: /en/api/api2/api/product.html  (query)

Nothing here bypasses authentication or any CAPTCHA — it's the documented
apiKey -> access-token flow, same as any legitimate integration would use.
"""
from dataclasses import dataclass, field

import httpx

from app.config import settings


class CJApiError(Exception):
    """Raised on a non-success response from CJ's API (bad key, rate limit,
    not-found, etc). Callers decide whether that fails the whole import job
    or just skips one item."""


@dataclass
class CJProductSummary:
    """One row from Product List v2 (listV2) — cheap to fetch in bulk, but
    thin on detail (no description, single image)."""
    pid: str
    sku: str
    name_en: str
    big_image: str
    sell_price: str
    category_id: str | None = None


@dataclass
class CJProductDetail:
    """Full detail for one product, from Product Details (query) — this is
    where the real description and the full image set live."""
    pid: str
    product_sku: str
    name_en: str
    description: str | None
    images: list[str] = field(default_factory=list)
    sell_price: str = "0"
    category_name: str | None = None


class CJClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key or settings.cj_api_key
        self.base_url = base_url or settings.cj_api_base_url
        self._access_token: str | None = None

    async def _get_access_token(self, client: httpx.AsyncClient) -> str:
        if self._access_token:
            return self._access_token

        if not self.api_key:
            raise CJApiError(
                "No CJ_API_KEY configured. Sign up at cjdropshipping.com, "
                "go to My CJ > Authorization > API, add an API key, and set "
                "it as the CJ_API_KEY variable on the backend service."
            )

        resp = await client.post(
            f"{self.base_url}/authentication/getAccessToken",
            json={"apiKey": self.api_key},
        )
        data = resp.json()
        if resp.status_code != 200 or not data.get("result"):
            raise CJApiError(f"CJ auth failed: {data.get('message', resp.text)}")

        self._access_token = data["data"]["accessToken"]
        return self._access_token

    async def search_products(
        self, keyword: str, page: int = 1, size: int = 20
    ) -> list[CJProductSummary]:
        """Product List v2 (listV2). `size` is capped at 100 by CJ's own API."""
        async with httpx.AsyncClient(timeout=30) as client:
            token = await self._get_access_token(client)
            resp = await client.get(
                f"{self.base_url}/product/listV2",
                params={"keyWord": keyword, "page": page, "size": min(size, 100)},
                headers={"CJ-Access-Token": token},
            )
            data = resp.json()
            if resp.status_code != 200 or not data.get("result"):
                raise CJApiError(f"CJ product search failed: {data.get('message', resp.text)}")

            content = data.get("data", {}).get("content") or []
            items: list[CJProductSummary] = []
            for page_block in content:
                for p in page_block.get("productList", []):
                    items.append(CJProductSummary(
                        pid=p["id"],
                        sku=p.get("sku") or p.get("spu") or p["id"],
                        name_en=p.get("nameEn", ""),
                        big_image=p.get("bigImage", ""),
                        sell_price=str(p.get("sellPrice", "0")),
                        category_id=p.get("categoryId"),
                    ))
            return items

    async def get_product_details(self, pid: str) -> CJProductDetail:
        """Product Details (query) — one call per product, used to backfill
        the description and full image set that listV2 doesn't provide."""
        async with httpx.AsyncClient(timeout=30) as client:
            token = await self._get_access_token(client)
            resp = await client.get(
                f"{self.base_url}/product/query",
                params={"pid": pid},
                headers={"CJ-Access-Token": token},
            )
            data = resp.json()
            if resp.status_code != 200 or not data.get("result"):
                raise CJApiError(f"CJ product details failed: {data.get('message', resp.text)}")

            p = data["data"]
            return CJProductDetail(
                pid=p["pid"],
                product_sku=p.get("productSku", p["pid"]),
                name_en=p.get("productNameEn") or p.get("productName", ""),
                description=p.get("description"),
                images=p.get("productImageSet") or ([p["bigImage"]] if p.get("bigImage") else []),
                sell_price=str(p.get("sellPrice", "0")),
                category_name=p.get("categoryName"),
            )
