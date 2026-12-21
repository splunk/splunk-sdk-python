# Copyright © 2011-2026 Splunk, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License"):
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import pytest

from splunklib import client


@pytest.fixture
def paginated_service() -> tuple[client.Service, list[tuple[int, int]]]:
    requests: list[tuple[int, int]] = []

    def handler(url: str, message: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        assert message["method"] == "GET"
        parsed = urlsplit(url)
        if parsed.path == "/services/server/info":
            body = (Path(__file__).parent / "data" / "services.server.info.xml").read_bytes()
            return {"status": 200, "headers": [], "body": BytesIO(body)}
        query = parse_qs(parsed.query)
        count = int(query["count"][0])
        offset = int(query["offset"][0])
        requests.append((count, offset))
        indices = range(7)[offset:] if count <= 0 else range(7)[offset : offset + count]
        entries = "".join(
            f"""<entry>
                <title>item-{index}</title>
                <link rel="alternate" href="https://localhost:8089/services/apps/local/item-{index}"/>
                <content type="text/xml"><s:dict><s:key name="sid">item-{index}</s:key></s:dict></content>
            </entry>"""
            for index in indices
        )
        body = (
            '<feed xmlns="http://www.w3.org/2005/Atom" '
            f'xmlns:s="http://dev.splunk.com/ns/rest"><title>Test collection</title>{entries}</feed>'
        )
        return {"status": 200, "headers": [], "body": BytesIO(body.encode())}

    service = client.Service(token="test-token", handler=handler)
    return service, requests


@pytest.mark.parametrize("collection_name", ["apps", "jobs"])
@pytest.mark.parametrize(
    ("count", "pagesize", "offset"),
    [
        (1, 5, 0),
        (3, 2, 0),
        (5, 2, 0),
        (3, 2, 1),
        (1, 5, 2),
        (4, 2, 0),
        (2, None, 1),
        (10, 3, 0),
        (2, 3, 7),
        (3, 2, 6),
    ],
)
def test_iteration_respects_count(
    paginated_service: tuple[client.Service, list[tuple[int, int]]],
    collection_name: str,
    count: int,
    pagesize: int | None,
    offset: int,
) -> None:
    service, _requests = paginated_service
    collection: client.ReadOnlyCollection = getattr(service, collection_name)

    entities = cast(Iterator[Any], collection.iter(count=count, pagesize=pagesize, offset=offset))
    actual = [entity.name for entity in entities]

    assert actual == [f"item-{index}" for index in range(7)[offset : offset + count]]


def test_iteration_requests_only_the_remaining_count(
    paginated_service: tuple[client.Service, list[tuple[int, int]]],
) -> None:
    service, requests = paginated_service

    entities = cast(Iterator[Any], service.apps.iter(count=3, pagesize=2))
    assert len(list(entities)) == 3
    assert requests == [(2, 0), (1, 2)]


@pytest.mark.parametrize("collection_name", ["apps", "jobs"])
@pytest.mark.parametrize("pagesize", [None, 2])
@pytest.mark.parametrize("explicit_unlimited_count", [False, True])
def test_unlimited_iteration(
    paginated_service: tuple[client.Service, list[tuple[int, int]]],
    collection_name: str,
    pagesize: int | None,
    explicit_unlimited_count: bool,
) -> None:
    service, _requests = paginated_service
    collection: client.ReadOnlyCollection = getattr(service, collection_name)
    count = collection.null_count if explicit_unlimited_count else None

    entities = cast(Iterator[Any], collection.iter(count=count, pagesize=pagesize))
    actual = [entity.name for entity in entities]

    assert actual == [f"item-{index}" for index in range(7)]


def test_zero_count_does_not_request_apps(
    paginated_service: tuple[client.Service, list[tuple[int, int]]],
) -> None:
    service, requests = paginated_service

    entities = cast(Iterator[Any], service.apps.iter(count=0, pagesize=2))
    assert list(entities) == []
    assert requests == []
