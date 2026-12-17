import ssl

from splunklib.ai.serialized_service import SerializedService
from splunklib.ai.tools import _mcp_verify  # pyright: ignore[reportPrivateUsage]
from splunklib.client import Service


class TestVerifySettings:
    def test_serialized_service_keeps_verify(self) -> None:
        s = SerializedService.from_service(Service(token="t", verify=True))
        assert s.verify is True
        assert s.connect()._verify is True  # pyright: ignore[reportPrivateUsage]

    def test_serialized_service_default_is_unverified(self) -> None:
        s = SerializedService.from_service(Service(token="t"))
        assert s.verify is False

    def test_mcp_client_follows_service(self) -> None:
        ctx = ssl.create_default_context()
        assert _mcp_verify(Service(token="t")) is False
        assert _mcp_verify(Service(token="t", verify=True)) is True
        assert _mcp_verify(Service(token="t", verify=True, context=ctx)) is ctx
