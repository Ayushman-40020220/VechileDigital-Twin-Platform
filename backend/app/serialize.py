from decimal import Decimal


def to_ddb(value):
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, int):
        return value
    if isinstance(value, dict):
        return {key: to_ddb(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_ddb(item) for item in value]
    if isinstance(value, Decimal):
        return value
    raise TypeError(f"Cannot store {type(value).__name__} in DynamoDB")


def from_ddb(value):
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {key: from_ddb(item) for key, item in value.items()}
    if isinstance(value, list):
        return [from_ddb(item) for item in value]
    return value


def public_item(item: dict) -> dict:
    data = from_ddb(item)
    data.pop("sk", None)
    return data
