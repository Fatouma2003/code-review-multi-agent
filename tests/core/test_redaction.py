from src.core.redaction import MASK, mask_finding_payload, mask_secrets


def test_masks_aws_key_and_assignments():
    raw = "key=AKIAABCDEFGHIJKLMNOP password=hunter2 token: 'abc12345'"
    masked = mask_secrets(raw)
    assert "AKIAABCDEFGHIJKLMNOP" not in masked
    assert "hunter2" not in masked
    assert "abc12345" not in masked
    assert MASK in masked


def test_masks_private_key_and_keeps_normal_text():
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----"
    assert mask_secrets(pem) == MASK
    assert mask_secrets("Aucun secret dans cette phrase.") == "Aucun secret dans cette phrase."


def test_masks_nested_payload_without_mutating_source():
    payload = {"evidence": "api_key=supersecret", "nested": [{"token": "ghp_1234567890abcdefghijklmno"}]}
    masked = mask_finding_payload(payload)
    assert masked["evidence"] == "api_key=" + MASK
    assert "ghp_" not in masked["nested"][0]["token"]
    assert payload["evidence"] == "api_key=supersecret"


def test_redacting_filter_masks_messages_and_exception_traces():
    import logging

    from src.core.redaction import RedactingFilter

    secret = "AKIAABCDEFGHIJKLMNOP"
    record = logging.LogRecord(
        "src.test",
        logging.ERROR,
        __file__,
        1,
        "échec avec %s",
        (secret,),
        None,
    )
    try:
        raise RuntimeError(f"jeton {secret}")
    except RuntimeError:
        import sys

        record.exc_info = sys.exc_info()

    assert RedactingFilter().filter(record) is True
    assert secret not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()
    assert secret not in (record.exc_text or "")
    assert "[REDACTED]" in (record.exc_text or "")
