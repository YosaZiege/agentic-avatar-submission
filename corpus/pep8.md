# PEP 8 — Python Style Guide Best Practices

## Comparisons to Singletons (`is None` vs `== None`)

PEP 8 specifies that comparisons to singletons like `None` should always use `is` or `is not`, never the equality operators `==` or `!=` (flagged by Ruff as `E711`). Custom objects can override `__eq__`, leading to unexpected behavior when comparing with `None`. Write `if value is None:` or `if value is not None:`.

## Type Checks (`isinstance` vs `type() ==`)

Object type comparisons should always use `isinstance(obj, cls)` instead of comparing types directly with `type(obj) == cls` (flagged by Ruff as `E721`). `isinstance()` properly handles subclasses and respects Python's object model and polymorphism.

## Explicit Exception Handling (Avoid Bare `except:`)

Never use a bare `except:` clause (flagged by Ruff as `E722`). A bare `except:` catches `SystemExit`, `KeyboardInterrupt`, and `asyncio.CancelledError`, masking real program interruption and bugs. Always catch the most specific exception type expected (such as `except ValueError:` or `except KeyError:`), or at minimum `except Exception:`.

## Unused Variables and Imports

Remove unused imports (`F401`) and unused local variables (`F841`). When catching an exception without inspecting the exception object, write `except ValueError:` instead of `except ValueError as e:`.

## Readable Control Flow and Naming

Use `snake_case` for functions and variables, `CapWords` for classes, and `UPPER_CASE` for module- and class-level constants. Prefer direct iteration (`for x in items:`) and list comprehensions over manual index loops when indices are not needed.
