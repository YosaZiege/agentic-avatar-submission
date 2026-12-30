# Python Classes and Object-Oriented Design

## Class Attributes vs Instance Attributes

Attributes defined directly in a class body (such as `class Cart: items = []`) are **class attributes** shared by every instance of that class. Mutating a mutable class attribute through `self.items.append(x)` modifies the single shared list across all instances, leaking state from one object into another.

Per-instance mutable state must always be created inside `__init__`:

```python
class Cart:
    def __init__(self):
        self.items = []

    def add(self, item):
        self.items.append(item)
```

Read-only lookup tables and constants (such as `RATES = {"vip": 0.8, "student": 0.9}`) are safe as class attributes as long as instances never mutate them.

## Proper Use of `__init__` and Encapsulation

The `__init__` method initializes each new object's state and should accept external collaborators (dependencies) or configuration values with sensible defaults so classes remain easy to test and reuse. Avoid hardcoding concrete external services inside `__init__` without allowing dependency injection.

## Inheritance and Method Overriding

Subclasses should honor the behavioral contract (preconditions, postconditions, and invariants) of their parent class. If overriding a method like `set_width` on a subclass unexpectedly mutates unrelated state (`self.height`), callers holding a reference typed as the base class will experience broken invariants. Prefer composition or a shared abstract base class / `Protocol` over forcing an unnatural inheritance hierarchy.

## Properties and Descriptors

Use `@property` when computed attributes or validation logic should be exposed with attribute syntax without breaking callers. Keep getters side-effect free and avoid mixing I/O operations such as `print()` inside domain calculation methods.
