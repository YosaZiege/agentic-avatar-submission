# pytest Testing and Assertion Introspection

## Writing `pytest` Test Functions and Assertion Introspection

`pytest` discovers test files matching `test_*.py` and executes functions whose names start with `test_`. Plain Python `assert` statements are automatically rewritten by pytest's assertion introspection to display rich, detailed failure diffs (showing left vs. right values, index mismatches, and local variables) without needing `unittest`'s `assertEqual` methods.

A good regression test must **fail** on the original buggy implementation and **pass** on the corrected implementation. Keep every assertion inside a `def test_...():` function — bare top-level `assert` statements are not collected as test items (pytest exits with code 5: no tests collected).

## Testing Exceptions with `pytest.raises`

To assert that invalid inputs raise an expected exception (such as `ValueError` or `ZeroDivisionError`), use the `pytest.raises` context manager:

```python
import pytest

def test_empty_raises():
    with pytest.raises(ValueError):
        average([])
```

## Capturing Standard Output with `capsys`

To test functions that write to `stdout` (like `print()`), accept pytest's built-in `capsys` fixture rather than monkey-patching `sys.stdout`:

```python
def test_countdown_output(capsys):
    assert countdown(3) == 0
    assert capsys.readouterr().out.split() == ["3", "2", "1"]
```

## Testing Scripts and Isolation

For top-level scripts without functions, run `subprocess.run([sys.executable, "main.py"], capture_output=True, text=True, check=True)` inside a `def test_script():` function and assert on `proc.stdout`. For mutable default bugs, always call the function at least twice omitting the default argument (`assert fn(1) == [1]` then `assert fn(2) == [2]`).
