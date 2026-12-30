"""Shared validation for sender setup and encoding."""

RGB_ORDERS = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
WHITE_MODES = ("None", "Zero", "Brighter", "Accurate")


def _color(rgb_order: str, white_mode: str) -> None:
    if rgb_order not in RGB_ORDERS:
        raise ValueError("invalid RGB order")
    if white_mode not in WHITE_MODES:
        raise ValueError("invalid white mode")


def _integer(value: int, name: str, low: int, high: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
