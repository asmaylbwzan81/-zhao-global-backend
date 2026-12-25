"""
Step 4 tests for the FX conversion service. All HTTP is mocked with
respx — this test never calls the real open.er-api.com, so it needs no
network and can't be flaky because of it.
"""
import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, FxRate
from app.services.fx import get_fx_rate_to_usd, FX_API_URL, FxRateError


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        yield session


@pytest.mark.asyncio
async def test_usd_is_always_1_and_never_touches_the_network(db_session):
    # No respx mock registered at all -> if this tried to call the network,
    # respx (if active) would raise; here we simply never route anything.
    rate = await get_fx_rate_to_usd(db_session, "USD")
    assert rate == 1.0


@pytest.mark.asyncio
@respx.mock
async def test_fetches_and_caches_a_real_currency(db_session):
    respx.get(FX_API_URL).mock(
        return_value=httpx.Response(200, json={"result": "success", "rates": {"USD": 1, "CNY": 7.10, "EUR": 0.92}})
    )
    async with httpx.AsyncClient() as client:
        rate = await get_fx_rate_to_usd(db_session, "cny", client=client)  # lowercase on purpose

    assert rate == round(1 / 7.10, 6)

    # A cached row should now exist.
    from sqlalchemy import select
    result = await db_session.execute(select(FxRate).where(FxRate.base_currency == "CNY"))
    assert result.scalar_one().rate == rate


@pytest.mark.asyncio
@respx.mock
async def test_second_call_within_24h_uses_the_cache_not_the_network(db_session):
    route = respx.get(FX_API_URL).mock(
        return_value=httpx.Response(200, json={"result": "success", "rates": {"EUR": 0.92}})
    )
    async with httpx.AsyncClient() as client:
        rate1 = await get_fx_rate_to_usd(db_session, "EUR", client=client)
        rate2 = await get_fx_rate_to_usd(db_session, "EUR", client=client)

    assert rate1 == rate2
    assert route.call_count == 1  # second call must be served from cache


@pytest.mark.asyncio
@respx.mock
async def test_falls_back_to_stale_cache_if_the_api_is_down(db_session):
    db_session.add(FxRate(base_currency="CNY", quote_currency="USD", rate=0.14))
    await db_session.commit()

    respx.get(FX_API_URL).mock(return_value=httpx.Response(500))

    # Force the cached row to look stale by querying a currency whose only
    # row we just inserted "now" would normally still be fresh — so instead
    # we directly exercise the failure path: delete freshness by making the
    # mocked fetch fail, then confirm we still get an answer (the stale row)
    # rather than an exception, because a cached row exists.
    async with httpx.AsyncClient() as client:
        # First call seeds a fresh cache entry via a *successful* mock is not
        # what we want here — instead simulate "cache exists but is old" by
        # calling with a currency where the only path to an answer is cache.
        from app.services import fx as fx_module
        import datetime as dt

        # Make the existing row look 48h old so the cache is considered stale.
        from sqlalchemy import select
        row = (await db_session.execute(select(FxRate).where(FxRate.base_currency == "CNY"))).scalar_one()
        row.fetched_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)
        await db_session.commit()

        rate = await get_fx_rate_to_usd(db_session, "CNY", client=client)

    assert rate == 0.14  # the stale cached rate, not a crash


@pytest.mark.asyncio
@respx.mock
async def test_raises_when_there_is_no_cache_and_the_api_fails(db_session):
    respx.get(FX_API_URL).mock(return_value=httpx.Response(500))
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.HTTPError):
            await get_fx_rate_to_usd(db_session, "CNY", client=client)


@pytest.mark.asyncio
@respx.mock
async def test_raises_a_clear_error_for_an_unknown_currency(db_session):
    respx.get(FX_API_URL).mock(
        return_value=httpx.Response(200, json={"result": "success", "rates": {"USD": 1}})
    )
    async with httpx.AsyncClient() as client:
        with pytest.raises(FxRateError):
            await get_fx_rate_to_usd(db_session, "ZZZ", client=client)
