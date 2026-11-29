from scripts.validate_contract import check_contract


def test_contract_and_examples():
    spec, count = check_contract()
    assert count >= 20
    for path in ("/auth/yandex", "/auth/refresh", "/images", "/reports"):
        assert "503" in spec["paths"][path]["post"]["responses"]
