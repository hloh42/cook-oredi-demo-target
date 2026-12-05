import pytest
from demo_lib.paynow import build_paynow_qr_payload, normalize_sg_mobile, tlv, verify_paynow_crc


def test_tlv_encodes_two_digit_length():
    assert tlv("53", "702") == "5303702"
    assert tlv("58", "SG") == "5802SG"


def test_normalize_sg_mobile_accepts_common_formats():
    assert normalize_sg_mobile("9123 4567") == "+6591234567"
    assert normalize_sg_mobile("+65 8765-4321") == "+6587654321"
    with pytest.raises(ValueError):
        normalize_sg_mobile("12345")


def test_build_paynow_qr_payload_structure_and_crc():
    payload = build_paynow_qr_payload("91234567", 3997, reference="ChiliCrab")
    assert "SG.PAYNOW" in payload
    assert "5303702" in payload
    assert "540539.97" in payload
    assert "+6591234567" in payload
    assert verify_paynow_crc(payload) is True


def test_build_paynow_qr_payload_rejects_non_positive_amount():
    with pytest.raises(ValueError):
        build_paynow_qr_payload("91234567", 0)
