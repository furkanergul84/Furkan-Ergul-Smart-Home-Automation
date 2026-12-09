import unittest
from decimal import Decimal

from smart_home import Energy, IncompatibleUnitError, InvalidValueError, Money


class TestEnergy(unittest.TestCase):
    def test_add_returns_new_object_and_keeps_operands(self):
        a, b = Energy("1.5"), Energy("2.25")
        total = a + b
        self.assertEqual(total, Energy("3.75"))
        self.assertEqual(a, Energy("1.5"))       # originals unchanged
        self.assertEqual(b, Energy("2.25"))
        self.assertIsNot(total, a)

    def test_decimal_precision_no_float_noise(self):
        self.assertEqual(Energy(0.1) + Energy(0.2), Energy("0.3"))

    def test_subtract(self):
        self.assertEqual(Energy(5) - Energy(2), Energy(3))

    def test_subtract_below_zero_rejected(self):
        with self.assertRaises(InvalidValueError):
            Energy(1) - Energy(2)

    def test_is_immutable(self):
        energy = Energy(1)
        with self.assertRaises(AttributeError):
            energy.kwh = Decimal(5)

    def test_rejects_negative_and_wrong_types(self):
        for bad in (-1, None, "abc", True, float("nan")):
            with self.subTest(bad=bad), self.assertRaises(InvalidValueError):
                Energy(bad)

    def test_incompatible_units_rejected(self):
        with self.assertRaises(IncompatibleUnitError):
            Energy(1) + Money(1)
        with self.assertRaises(IncompatibleUnitError):
            Energy(1) + 5

    def test_from_power(self):
        # 2000 W for 3 h = 6 kWh
        self.assertEqual(Energy.from_power(2000, 3), Energy(6))

    def test_multiply_and_compare(self):
        self.assertEqual(Energy(2) * 3, Energy(6))
        self.assertEqual(3 * Energy(2), Energy(6))
        self.assertLess(Energy(1), Energy(2))

    def test_str(self):
        self.assertEqual(str(Energy("1.23456")), "1.235 kWh")


class TestMoney(unittest.TestCase):
    def test_add_same_currency(self):
        self.assertEqual(Money("10.50") + Money("4.50"), Money(15))

    def test_different_currency_rejected(self):
        with self.assertRaises(IncompatibleUnitError):
            Money(1, "TRY") + Money(1, "EUR")

    def test_invalid_currency(self):
        with self.assertRaises(InvalidValueError):
            Money(1, "TL")

    def test_rounding_half_up(self):
        self.assertEqual(Money("2.345").rounded(), Money("2.35"))
        self.assertEqual(str(Money("2.344")), "2.34 TRY")

    def test_immutable(self):
        money = Money(1)
        with self.assertRaises(AttributeError):
            money.amount = Decimal(2)


if __name__ == "__main__":
    unittest.main()
