"""Certificate stores for the Android port's Python.

The unofficial Blender Android port ships a CPython build whose SSL module has
no default trust store, so every HTTPS call dies with
CERTIFICATE_VERIFY_FAILED before a single byte is sent. This module finds a
bundle the interpreter can actually use, in this order:

1. ``certifi`` when it happens to be importable
2. ``SSL_CERT_FILE`` / ``SSL_CERT_DIR`` from the environment
3. the places the port is likely to ship one: its own ``ssl/cacert.pem``, the
   Android system store, ``ca-certificates.crt`` next to the interpreter
4. ``cacert.pem`` bundled inside this add-on, which always travels with the zip

The winner is remembered and shown in the panel. A TLS failure moves on to the
next candidate rather than falling back to an unverified connection; an
unverified connection is used only when no bundle exists at all, and the panel
says so in plain words.
"""

import os
import ssl
import sys

BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cacert.pem")

_state = {"resolved": None, "bad": set(), "done": False}


def _port_files():
    """Bundle paths the port plausibly ships, best guess first."""
    bases = []
    for candidate in (
        getattr(sys, "prefix", "") or "",
        os.path.dirname(os.path.abspath(sys.executable or "")),
        os.path.dirname(os.path.abspath(getattr(ssl, "__file__", "") or "")),
    ):
        if candidate and candidate not in bases:
            bases.append(candidate)

    paths = []
    for base in bases:
        paths.extend(
            [
                os.path.join(base, "cacert.pem"),
                os.path.join(base, "ssl", "cacert.pem"),
                os.path.join(base, "etc", "ssl", "certs", "ca-certificates.crt"),
            ]
        )
    paths.extend(
        [
            "/etc/ssl/certs/ca-certificates.crt",
            "/etc/ssl/cert.pem",
            "/etc/pki/tls/certs/ca-bundle.crt",
            "/usr/local/etc/openssl/cert.pem",
        ]
    )
    return paths


def _port_dirs():
    """Directories of hashed certificates, as OpenSSL's capath expects."""
    return [
        "/system/etc/security/cacerts",  # Android system store
        "/apex/com.android.conscrypt/cacerts",  # Android 14+
        "/data/misc/keychain/cacerts-added",  # CAs the user installed
        "/etc/ssl/certs",
    ]


def candidates():
    """Every place to look, as ``(label, path, kind)`` in priority order."""
    out = []

    try:  # 1. certifi, when the build happens to include it
        import certifi

        where = getattr(certifi, "where", None)
        path = where() if callable(where) else ""
        if path:
            out.append(("certifi", path, "file"))
    except Exception:
        pass

    # 2. what the environment asks for
    env_file = os.environ.get("SSL_CERT_FILE") or ""
    if env_file:
        out.append(("SSL_CERT_FILE", env_file, "file"))
    env_dir = os.environ.get("SSL_CERT_DIR") or ""
    if env_dir:
        out.append(("SSL_CERT_DIR", env_dir, "dir"))

    # 3. where the port would keep one
    for path in _port_files():
        out.append((_short(path), path, "file"))
    for path in _port_dirs():
        out.append((path, path, "dir"))

    # 4. the copy that ships inside the add-on
    out.append(("bundled cacert.pem", BUNDLED, "file"))
    return out


def _short(path):
    prefix = getattr(sys, "prefix", "") or ""
    if prefix and path.startswith(prefix):
        return path[len(prefix):].lstrip("/") or path
    return path


def _usable(path, kind):
    """Cheap check before handing a path to OpenSSL."""
    try:
        if kind == "dir":
            return os.path.isdir(path) and bool(os.listdir(path))
        if not os.path.isfile(path):
            return False
        with open(path, "rb") as handle:
            return b"BEGIN CERTIFICATE" in handle.read()
    except Exception:
        return False


def _build(path, kind):
    if kind == "dir":
        return ssl.create_default_context(capath=path)
    return ssl.create_default_context(cafile=path)


def resolve(force=False):
    """Return ``(label, path, context)`` for the first bundle that loads.

    The result, including "nothing found", is cached: the panel asks for it on
    every redraw and parsing a bundle is not cheap.
    """
    if _state["resolved"] is not None and not force:
        return _state["resolved"]
    if _state["done"] and not force:
        return None
    for label, path, kind in candidates():
        if label in _state["bad"]:
            continue
        if not _usable(path, kind):
            continue
        try:
            context = _build(path, kind)
        except Exception:
            continue
        _state["resolved"] = (label, path, context)
        _state["done"] = True
        return _state["resolved"]
    _state["resolved"] = None
    _state["done"] = True
    return None


def invalidate():
    """Give up on the bundle that just failed, so the next one is tried."""
    resolved = _state["resolved"]
    if not resolved:
        return False
    _state["bad"].add(resolved[0])
    _state["resolved"] = None
    _state["done"] = False
    return True


def reset():
    _state["resolved"] = None
    _state["bad"] = set()
    _state["done"] = False


def context():
    """Return ``(context, label)``. ``label`` is "unverified" only when no
    certificate bundle exists anywhere, which is the one case where an
    unverified connection is used."""
    found = resolve()
    if found:
        return found[2], found[0]
    return ssl._create_unverified_context(), "unverified"


def describe():
    """Short text for the panel: which bundle is in use."""
    found = resolve()
    if found:
        return found[0]
    return "none found (connection not verified)"
