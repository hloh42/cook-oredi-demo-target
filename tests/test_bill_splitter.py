import pytest
from demo_lib.bill_splitter import build_whatsapp_link, calculate_sg_total, crc16_ccitt


def test_calculate_sg_total_with_service_and_gst():
    # $100.00 -> +10% ($110.00) -> +9% GST ($119.90)
    assert calculate_sg_total(10000) == 11990


def test_calculate_sg_total_negative_raises():
    with pytest.raises(ValueError):
        calculate_sg_total(-50)


def test_crc16_ccitt_standard_vector():
    # Standard EMVCo check vector "123456789" -> 0x29B1
    assert crc16_ccitt("123456789") == "29B1"


def test_build_whatsapp_link_formats_phone_and_encodes():
    url = build_whatsapp_link("+65 9123-4567", "PayNow $12.50 pls!")
    assert url == "https://wa.me/6591234567?text=PayNow%20%2412.50%20pls%21"
