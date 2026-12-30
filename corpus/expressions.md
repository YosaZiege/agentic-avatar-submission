# Python Expressions, Generators, and Control Flow

## Generator `yield` Expressions and Lazy Evaluation

A function containing the `yield` keyword is a **generator function**. Calling it returns a generator iterator without executing the body immediately; each `next()` call resumes execution until the next `yield`, producing values lazily one at a time with constant memory. Remember that generators can only be iterated once unless recreated.

## Boolean Logic (`and` vs `or`) and Range Checks

Confusing `and` with `or` is a classic logic bug. Checking whether a value lies inside an interval requires **both** bounds to hold (`age > 12 and age < 20`, or chained `12 < age < 20`). Using `or` (`age > 12 or age < 20`) evaluates to `True` for every number!

## Chained Comparisons

Python supports chained comparisons like `low < x < high`, which evaluates `(low < x) and (x < high)`. Accidentally reversing the second operator (`low < x > high`) checks that `x` is greater than both `low` and `high`, not between them.

## `for ... else` Clause Semantics

In Python, the `else:` block attached to a `for` or `while` loop executes **only if the loop finished normally without hitting `break`**. Returning inside the `if` branch already exits the function, while putting an unindented `else:` on `for` versus `if` can cause subtle control-flow mistakes.

## Missing `return` Statements and Variable Shadowing

A Python function that reaches the end of its body without executing a `return` statement implicitly returns `None`. Assigning to a local variable (`result = x * 2`) without returning it is a frequent beginner bug. Likewise, accidentally referencing the collection variable (`values * values` or `last = items`) instead of the loop element (`v * v` or `last = item`) raises `TypeError` or returns the wrong object.
