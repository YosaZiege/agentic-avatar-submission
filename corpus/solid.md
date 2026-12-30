# SOLID Object-Oriented Design Principles in Python

## Single Responsibility Principle (SRP)

A class or method should have only **one reason to change**. A frequent SRP violation (`SOLID-SRP`) is mixing pure business logic (returning a computed price, discount, or score) with side-effecting I/O such as `print()` formatting, file writes, or network calls inside the same method.

Refactor SRP violations by keeping calculation methods pure (compute and return the value without calling `print`) and delegating formatting or output to a separate presenter/formatter function or caller.

## Open/Closed Principle (OCP)

Software entities should be **open for extension, but closed for modification**. Long `if/elif/elif` chains branching on a type tag or string kind (`if kind == "vip": ... elif kind == "student": ... elif kind == "regular": ...`, flagged as `SOLID-OCP`) require editing existing code every time a new variant is added.

In Python, replace `if/elif` dispatch chains with a dictionary strategy mapping (e.g., `RATES = {"vip": 0.8, "student": 0.9, "regular": 1.0}` or a dict of callable strategies) so new discount rules can be registered without modifying the calculation logic.

## Liskov Substitution Principle (LSP)

Objects of a subclass must be substitutable for objects of their base class without breaking correctness or invariants (`SOLID-LSP`). The classic counterexample is making `class Square(Rectangle):` override `set_width(w)` to set **both** `self.width = w` and `self.height = w` — breaking callers that expect setting a rectangle's width to leave its height unchanged.

Fix LSP violations by removing the invalid inheritance relationship: make `Square` and `Rectangle` independent sibling classes (optionally sharing a minimal `Shape` abstract base class or `Protocol` exposing `.area()`).

## Interface Segregation Principle (ISP)

Clients should not be forced to depend on methods they do not use. In Python, define small, focused `typing.Protocol` interfaces (for example `Sender`, `Classifier`, or `Formatter`) rather than monolithic base classes.

## Dependency Inversion Principle (DIP)

High-level modules should not depend directly on low-level concrete implementations; both should depend on abstractions (`SOLID-DIP`). Hardcoding `self.sender = EmailSender()` directly inside `OrderService.__init__(self)` tightly couples the service to one concrete class and makes unit testing difficult.

Fix DIP violations using **constructor dependency injection** with a backwards-compatible default:

```python
class OrderService:
    def __init__(self, sender=None):
        self.sender = sender if sender is not None else EmailSender()
```

This keeps zero-argument `OrderService()` working while letting tests inject a mock or fake sender cleanly.
