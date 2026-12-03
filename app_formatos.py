from decimal import Decimal


def brl(v):
    n = Decimal(str(v or 0))
    return "R$ " + f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
