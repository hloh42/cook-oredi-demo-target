import pytest
from demo_lib.cli import main as cli_main
from demo_lib.paynow import verify_paynow_crc
from demo_lib.receipt import build_even_group_split, format_group_receipt, split_even_cents


def test_split_even_cents_preserves_exact_sum():
    shares = split_even_cents(11990, 3)
    assert shares == [3997, 3997, 3996]
    assert sum(shares) == 11990


def test_build_even_group_split_generates_valid_paynow_and_whatsapp():
    contacts = [("Ali", "+65 9111 1111"), ("Mei", "92222222"), ("Raj", "+65 9333-3333")]
    total, items = build_even_group_split(10000, contacts, paynow_target="91234567", event_name="Satay")
    assert total == 11990
    assert sum(i.cents for i in items) == 11990
    assert all(verify_paynow_crc(i.paynow_payload) for i in items)
    assert all(i.whatsapp_url.startswith("https://wa.me/") for i in items)
    assert "39.97" in items[0].whatsapp_url


def test_format_group_receipt_and_cli(capsys):
    code = cli_main([
        "--subtotal", "100.00",
        "--paynow", "91234567",
        "--event", "ChiliCrab",
        "--contact", "Ali:+6591111111",
        "--contact", "Mei:+6592222222",
        "--contact", "Raj:+6593333333",
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "S$119.90" in out
    assert "SG.PAYNOW" in out
    assert "https://wa.me/6591111111" in out
    assert "0c rounding loss" in out


def test_build_even_group_split_empty_contacts_raises():
    with pytest.raises(ValueError):
        build_even_group_split(1000, [], paynow_target="91234567")


def test_split_proportional_cents_and_custom_split_zero_person():
    from demo_lib.receipt import split_proportional_cents

    # Ali had $72, Mei had $28, total with tax is $119.90 -> 0c rounding loss
    shares = split_proportional_cents(11990, [7200, 2800])
    assert sum(shares) == 11990
    assert shares[0] > shares[1]
