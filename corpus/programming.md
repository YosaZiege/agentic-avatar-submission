# Python Programming FAQ

## Why are default values shared between objects? (Mutable Default Arguments)

In Python, default parameter values are evaluated **once** when the `def` statement executes, not each time the function is called. If you use a mutable object such as a `list`, `dict`, or `set` as a default argument (for example `def append_item(value, items=[]):`), every call that omits `items` mutates and shares the exact same list object in memory.

Ruff flags this bug as `B006` ("Do not use mutable data structures for parameter defaults"). The idiomatic fix is to use `None` as a sentinel default value and allocate a fresh container inside the function body:

```python
def append_item(value, items=None):
    if items is None:
        items = []
    items.append(value)
    return items
```

## Off-by-One Errors in Loops and Indexing

Python sequences are zero-indexed, so valid indices for a sequence `values` run from `0` through `len(values) - 1`. Writing `for i in range(len(values) + 1):` causes `values[i]` to access index `len(values)`, raising `IndexError: list index out of range`.

Fix off-by-one loops by iterating over `range(len(values))`, or even better, iterating directly over the elements (`for value in values:`) or using `enumerate(values)` when you need both index and element.

## Mutating a List While Iterating Over It

Removing or inserting elements on a list while iterating directly over that same list (`for x in items: if x < 0: items.remove(x)`) shifts subsequent elements left while the internal iterator advances forward, silently skipping consecutive matching items.

Always build a new list with a list comprehension (`[x for x in items if x >= 0]`), iterate over a shallow copy (`for x in items[:]:`), or replace contents in place using slice assignment (`items[:] = [x for x in items if x >= 0]`).

## Infinite Loops in While Statements

A `while` loop terminates only when its condition eventually becomes false or a `break`/`return`/`raise` statement executes. If a loop variable referenced in the condition (such as `while n > 0:`) is never updated inside the loop body, the program hangs forever. Ensure every path through the loop makes progress toward the termination condition (for example `n -= 1`).

## Late Binding in Closures

Python closures bind variables by name (late binding), not by value at definition time. Creating lambdas or inner functions inside a `for` loop (`[lambda: i for i in range(5)]`) makes every function return the final loop value (`4`). Capture the current loop value as a default parameter (`lambda i=i: i`) or use `functools.partial`.

## Integer Division vs True Division

In Python 3, `/` performs true floating-point division (`5 / 2 == 2.5`) while `//` performs floor integer division (`5 // 2 == 2`). Using `//` when computing ratios, averages, or percentages silently truncates fractional values. Always check whether float division (`/`) or integer floor division (`//`) matches the mathematical specification.
