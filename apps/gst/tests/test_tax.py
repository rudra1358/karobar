from decimal import Decimal as D

import pytest

from apps.gst.tax import TaxMode, line_tax, money, order_totals, tax_mode


def _mode(supplier="24", delivery="24", registered=True, charges=True):
    return tax_mode(
        business_registered=registered,
        supplier_charges_gst=charges,
        supplier_state=supplier,
        delivery_state=delivery,
    )


class TestTaxMode:
    def test_same_state_is_cgst_and_sgst(self):
        assert _mode("24", "24") == TaxMode.SAME_STATE

    def test_different_state_is_igst(self):
        assert _mode("27", "24") == TaxMode.OTHER_STATE

    def test_union_territory_without_legislature_is_utgst(self):
        assert _mode("04", "04") == TaxMode.SAME_UT  # Chandigarh
        assert _mode("38", "38") == TaxMode.SAME_UT  # Ladakh

    def test_delhi_has_sgst(self):
        assert _mode("07", "07") == TaxMode.SAME_STATE

    def test_other_territory_is_always_igst(self):
        assert _mode("97", "97") == TaxMode.OTHER_STATE
        assert _mode("97", "24") == TaxMode.OTHER_STATE

    def test_no_tax_when_the_business_is_not_registered(self):
        assert _mode(registered=False) == TaxMode.NONE

    def test_no_tax_when_the_supplier_does_not_charge_gst(self):
        assert _mode(charges=False) == TaxMode.NONE

    def test_unknown_state_shows_the_whole_rate_as_igst(self):
        assert _mode("", "24") == TaxMode.OTHER_STATE


class TestLineTax:
    def test_same_state_splits_the_rate_in_half(self):
        line = line_tax(quantity=D("10"), rate=D("100"), gst_rate=D("18"), mode=TaxMode.SAME_STATE)
        assert (line.taxable, line.cgst, line.sgst, line.igst) == (
            D("1000.00"),
            D("90.00"),
            D("90.00"),
            D("0.00"),
        )
        assert line.total == D("1180.00")

    def test_other_state_charges_igst(self):
        line = line_tax(quantity=D("10"), rate=D("100"), gst_rate=D("18"), mode=TaxMode.OTHER_STATE)
        assert (line.cgst, line.sgst, line.igst) == (D("0.00"), D("0.00"), D("180.00"))

    def test_discount_comes_off_before_tax(self):
        line = line_tax(
            quantity=D("4"),
            rate=D("250"),
            discount_percent=D("10"),
            gst_rate=D("5"),
            mode=TaxMode.OTHER_STATE,
        )
        assert (line.gross, line.discount, line.taxable, line.igst) == (
            D("1000.00"),
            D("100.00"),
            D("900.00"),
            D("45.00"),
        )

    def test_each_half_is_rounded_on_its_own(self):
        # 0.25% of 333.33 = 0.833325; each half 0.4166625 -> 0.42
        line = line_tax(
            quantity=D("1"), rate=D("333.33"), gst_rate=D("0.25"), mode=TaxMode.SAME_STATE
        )
        assert line.cgst == line.sgst == D("0.42")
        assert line.tax == D("0.84")

    def test_half_paisa_rounds_up(self):
        # 5% of 0.10 = 0.005 -> 0.01
        line = line_tax(quantity=D("1"), rate=D("0.10"), gst_rate=D("5"), mode=TaxMode.OTHER_STATE)
        assert line.igst == D("0.01")

    def test_part_quantities(self):
        line = line_tax(
            quantity=D("2.5"), rate=D("41.30"), gst_rate=D("40"), mode=TaxMode.OTHER_STATE
        )
        assert line.taxable == D("103.25")
        assert line.igst == D("41.30")

    def test_no_gst_mode_charges_nothing_whatever_the_rate(self):
        line = line_tax(quantity=D("3"), rate=D("10"), gst_rate=D("18"), mode=TaxMode.NONE)
        assert line.tax == D("0.00")
        assert line.gst_rate == D("0")

    def test_zero_rate(self):
        line = line_tax(quantity=D("3"), rate=D("10"), gst_rate=D("0"), mode=TaxMode.SAME_STATE)
        assert line.total == D("30.00")

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"quantity": D("-1")},
            {"rate": D("-1")},
            {"discount_percent": D("101")},
            {"gst_rate": D("-5")},
        ],
    )
    def test_impossible_numbers_are_refused(self, kwargs):
        values = {"quantity": D("1"), "rate": D("1"), "gst_rate": D("5"), "mode": TaxMode.NONE}
        values.update(kwargs)
        with pytest.raises(ValueError):
            line_tax(**values)

    def test_float_is_refused(self):
        with pytest.raises(TypeError):
            line_tax(quantity=1.5, rate=D("1"), gst_rate=D("5"), mode=TaxMode.NONE)
        with pytest.raises(TypeError):
            money(0.1)


class TestOrderTotals:
    def _lines(self, mode):
        return [
            line_tax(quantity=D("3"), rate=D("33.33"), gst_rate=D("18"), mode=mode),
            line_tax(quantity=D("1"), rate=D("10.10"), gst_rate=D("5"), mode=mode),
            line_tax(quantity=D("2"), rate=D("15.55"), gst_rate=D("18"), mode=mode),
        ]

    def test_total_is_the_sum_of_rounded_lines(self):
        totals = order_totals(self._lines(TaxMode.SAME_STATE), round_off=False)
        # Line 1: 99.99 -> 9.00 + 9.00 (8.9991 each half rounds to 9.00)
        # Line 2: 10.10 -> 0.25 + 0.25 (0.2525)
        # Line 3: 31.10 -> 2.80 + 2.80 (2.799)
        assert totals.taxable == D("141.19")
        assert totals.cgst == totals.sgst == D("12.05")
        assert totals.grand_total == D("165.29")
        assert totals.round_off == D("0.00")

    def test_round_off_to_the_nearest_rupee(self):
        totals = order_totals(self._lines(TaxMode.SAME_STATE), round_off=True)
        assert totals.grand_total == D("165.00")
        assert totals.round_off == D("-0.29")

    def test_round_off_half_a_rupee_goes_up(self):
        line = line_tax(quantity=D("1"), rate=D("10.50"), gst_rate=D("0"), mode=TaxMode.NONE)
        totals = order_totals([line], round_off=True)
        assert (totals.grand_total, totals.round_off) == (D("11.00"), D("0.50"))

    def test_summary_by_rate(self):
        totals = order_totals(self._lines(TaxMode.OTHER_STATE), round_off=False)
        assert [(row.gst_rate, row.taxable, row.igst) for row in totals.by_rate] == [
            (D("5"), D("10.10"), D("0.51")),
            (D("18"), D("131.09"), D("18.00") + D("5.60")),
        ]

    def test_empty_order(self):
        totals = order_totals([], round_off=True)
        assert totals.grand_total == D("0.00")
        assert totals.by_rate == []
