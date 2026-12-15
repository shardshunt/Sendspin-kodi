import asyncio
import threading


async def run_blocking(function, *args):
    """Run a blocking call without relying on the loop's executor Future bridge.

    Some Kodi Python runtimes return a non-standard Future from their default
    executor, which asyncio.wrap_future rejects. Resolve a loop-owned Future
    explicitly from the worker thread instead.
    """
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    def complete(value=None, error=None):
        if result.done():
            return
        if error is not None:
            result.set_exception(error)
        else:
            result.set_result(value)

    def worker():
        try:
            value = function(*args)
        except BaseException as error:
            loop.call_soon_threadsafe(complete, None, error)
        else:
            loop.call_soon_threadsafe(complete, value, None)

    threading.Thread(target=worker, daemon=True).start()
    return await result
