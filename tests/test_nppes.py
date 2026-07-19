"""NPI normalization — registry HTTP is mocked."""

from unittest.mock import patch

from backend.services.identity.nppes import lookup_npi, normalize_npi


def test_normalize_npi():
    assert normalize_npi("1234567890") == "1234567890"
    assert normalize_npi("123-456-7890") == "1234567890"
    assert normalize_npi("123") is None


def test_lookup_npi_individual():
    fake = {
        "results": [{
            "enumeration_type": "NPI-1",
            "basic": {
                "first_name": "Jane",
                "last_name": "Doe",
                "credential": "MD",
                "status": "A",
            },
            "taxonomies": [{"primary": True, "desc": "Internal Medicine"}],
            "addresses": [{"address_purpose": "LOCATION", "city": "Philadelphia", "state": "PA"}],
        }],
    }

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return fake

    with patch("backend.services.identity.nppes.requests.get", return_value=_Resp()):
        result = lookup_npi("1234567890")

    assert result["verified"] is True
    assert result["name"] == "Jane Doe"
    assert result["credential"] == "MD"
    assert result["taxonomy"] == "Internal Medicine"
