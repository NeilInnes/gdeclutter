"""Actual host vs registrable (primary) domain from an email or hostname."""

from __future__ import annotations

import tldextract

# Bundled Public Suffix List only — no network, no on-disk cache.
_EXTRACTOR = tldextract.TLDExtract(cache_dir=False, suffix_list_urls=())


def actual_domain(host_or_email: str) -> str:
    """Return the full host (actual domain), lowercased."""
    value = (host_or_email or "").lower().strip()
    if "@" in value:
        value = value.rsplit("@", 1)[-1]
    return value.strip(".")


def primary_domain(host_or_email: str) -> str:
    """Return the registrable domain (eTLD+1), e.g. mail.foo.co.uk → foo.co.uk.

    Falls back to the host itself for IPs, empty values, or unknown suffixes.
    """
    host = actual_domain(host_or_email)
    if not host:
        return ""
    extracted = _EXTRACTOR(host)
    ipv4 = getattr(extracted, "ipv4", None)
    if ipv4:
        return host
    if extracted.domain and extracted.suffix:
        return f"{extracted.domain}.{extracted.suffix}"
    if extracted.fqdn:
        return extracted.fqdn
    return host
