# Asyncio Coroutines, Tasks, and Cancellation

## Creating Tasks with `asyncio.create_task`

`asyncio.create_task(coro)` schedules a coroutine to run concurrently on the running event loop and returns a `Task` object. Always keep a strong reference to background tasks (for example in a `set` with `task.add_done_callback(tasks.discard)`) so the garbage collector does not destroy running tasks mid-execution.

## Task Cancellation and `CancelledError`

Calling `task.cancel()` requests that a running `Task` raise `asyncio.CancelledError` at the next `await` point. Because `CancelledError` inherits from `BaseException` (not `Exception` since Python 3.8), a bare `except:` accidentally swallows cancellation and prevents graceful shutdown.

If a coroutine catches `asyncio.CancelledError` to release resources or flush buffers, it should normally re-raise `CancelledError` so callers and supervisors know the task was cancelled. Always `await` cancelled tasks (handling `CancelledError`) to ensure cleanup finishes cleanly.

## Avoiding Blocking Calls Inside Async Functions

Never call blocking I/O or CPU-bound functions (like synchronous `subprocess.run` or heavy database queries) directly on the event loop thread. Offload synchronous blocking work with `await asyncio.to_thread(fn, *args)` so WebSocket streams and concurrent requests stay responsive.
