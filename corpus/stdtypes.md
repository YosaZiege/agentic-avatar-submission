# Python Built-in Types and Common Runtime Errors

## Dictionary `get()` Method and Default Values

Accessing a missing dictionary key with `d[key]` raises `KeyError`. Using `dict.get(key, default)` safely returns `default` when `key` is absent — or `None` if no default is provided.

A very common bug is calling `value = counter.get(key)` (which defaults to `None`) and then performing `value + 1` or `name.strip()`, raising `TypeError` or `AttributeError` when the key is missing. Supply an appropriate typed default such as `counter.get(key, 0)` or `user.get("name", "")`, or explicitly guard against `None`.

## Guarding Against `ZeroDivisionError`

Dividing by `len(values)` (for example `sum(values) / len(values)`) raises `ZeroDivisionError` whenever `values` is empty (`[]`). Always guard empty-collection denominators with an explicit check (`if not values: return 0` or `raise ValueError("values must not be empty")`) depending on the API contract.

## Handling `None` and `AttributeError`

When a function or dictionary lookup can return `None`, calling methods like `.strip()`, `.lower()`, or indexing directly raises `AttributeError: 'NoneType' object has no attribute ...`. Check `if value is None:` before dereferencing, or default to an empty string/collection.

## Indexing First and Last Elements

In Python, `values[0]` accesses the first element and `values[-1]` accesses the last element. Accessing `values[0]` twice instead of `values[-1]` is a common copy-paste bug, and indexing an empty sequence raises `IndexError`. Guard empty sequences before indexing.

## Mutable vs Immutable Sequences

`list`, `dict`, and `set` are mutable and change in place (`append`, `extend`, `pop`, `remove`, `update`). Notice that in-place list methods like `list.sort()` and `list.append()` return `None`, not the modified list. Use `sorted(items)` when you want a new sorted list returned.
