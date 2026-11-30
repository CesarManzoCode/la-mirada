"""HTTP GET for the three sources with the contract User-Agent (§4)."""

import socket
import urllib.error
import urllib.request

from lamirada import __version__

DEFAULT_BASE_URL = "https://la-mirada.pages.dev"
DEFAULT_TIMEOUT = 300


class NetworkUnavailable(Exception):
    """No network: DNS or connection error, no HTTP response at all."""


def user_agent(base_url=DEFAULT_BASE_URL):
    return f"la-mirada/{__version__} (+{base_url.rstrip('/')}/contacto/)"


def fetch(url, accept=None, timeout=DEFAULT_TIMEOUT, base_url=DEFAULT_BASE_URL):
    """Return the body of `url`. HTTP errors propagate as urllib.error.HTTPError."""
    headers = {"User-Agent": user_agent(base_url)}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError:
        raise
    except urllib.error.URLError as e:
        raise NetworkUnavailable(f"{url}: {e.reason}") from e
    except (socket.gaierror, ConnectionError) as e:
        raise NetworkUnavailable(f"{url}: {e}") from e


def get(config, url, accept=None):
    """fetch() with the timeout and base URL of the loaded configuration."""
    return fetch(
        url,
        accept=accept,
        timeout=config["sources"]["timeout_seconds"],
        base_url=config["site"]["base_url"],
    )
