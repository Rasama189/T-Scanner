import asyncio

from backend.supervise import forever, restarts


def test_forever_restarts_after_error():
    calls = []

    async def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("errore simulato")
        await asyncio.sleep(10)  # terza volta: lavora normalmente

    async def main():
        task = forever("prova", flaky, delay=0.01)
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(main())
    assert len(calls) == 3
    assert restarts["prova"] == 2
