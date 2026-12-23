"""`kremy._errors` loads a display on first use, and says so for a name it has none of."""
import pytest

import kremy._errors as errors


def test_a_name_it_has_none_of_is_an_attribute_error() -> None:
    with pytest.raises(AttributeError) as caught:
        getattr(errors, "NoSuchDisplay")
    assert str(caught.value) == "module 'kremy._errors' has no attribute 'NoSuchDisplay'"
