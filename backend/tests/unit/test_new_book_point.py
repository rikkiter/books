from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.reports import NewBook


@pytest.mark.parametrize("point", [None, "omitted"])
def test_new_book_requires_a_specific_point(point):
    body = {"type": "new_book", "title": "Книга", "author": "Автор", "photo_id": uuid4()}
    if point != "omitted":
        body["point_id"] = point
    with pytest.raises(ValidationError):
        NewBook.model_validate(body)


def test_new_book_accepts_a_point_after_placement():
    point_id = uuid4()
    body = NewBook(
        type="new_book", title="Книга", author="Автор", photo_id=uuid4(), point_id=point_id
    )
    assert body.point_id == point_id
