"""Exercise the outbound website transport without making network requests."""
import socket

import httpx
import pytest

from app.modules.companies import sources


@pytest.mark.parametrize("address", ["93.184.216.34", "2606:4700:4700::1111"])
def test_website_check_pins_validated_address_and_keeps_tls_hostname(monkeypatch, address):
    requests = []

    def resolve(host, port, *, type):
        assert (host, port, type) == ("example.test", 8443, socket.SOCK_STREAM)
        return [(None, None, None, None, (address, port))]

    def respond(request):
        requests.append(request)
        assert request.url.host == address
        assert request.headers["Host"] == "example.test:8443"
        assert request.extensions["sni_hostname"] == "example.test"
        return httpx.Response(302, headers={"Location": "https://other.example.test"})

    client = httpx.Client

    def transport_client(**kwargs):
        assert kwargs["trust_env"] is False
        return client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(sources.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(sources.httpx, "Client", transport_client)
    assert sources.check_approved_website("https://example.test:8443/info")[-1] == "REDIRECT_NOT_FOLLOWED"
    assert len(requests) == 1


def test_website_check_rejects_a_dns_result_with_a_private_address(monkeypatch):
    def resolve(*_args, **_kwargs):
        return [(None, None, None, None, (address, 443)) for address in ("93.184.216.34", "127.0.0.1")]

    def forbidden_client(**_kwargs):
        pytest.fail("A prohibited resolution must stop before connecting")

    monkeypatch.setattr(sources.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(sources.httpx, "Client", forbidden_client)
    assert sources.check_approved_website("https://example.test")[-1] == "NON_PUBLIC_ADDRESS_BLOCKED"
