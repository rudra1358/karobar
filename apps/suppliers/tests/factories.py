"""Test data for suppliers. Names are fictional; GSTINs are made up here (a fictional
PAN starting with ZZ, with a correct check character), never real ones."""

from apps.gst.gstin import check_character
from apps.suppliers import services


def fake_gstin(state: str = "24", pan: str = "ZZAPZ0001Z") -> str:
    first_14 = f"{state}{pan}1Z"
    return first_14 + check_character(first_14)


def make_supplier(business, name="Patel Hardware", by=None, **fields):
    return services.create_supplier(business=business, by=by, name=name, **fields)
