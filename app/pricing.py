"""Reference price: an admin-typed formula over the pot price, the planting-style price and the plant/spike counts.

The formula is plain arithmetic (+ - * / and brackets) on the names in VARS. It is parsed with `ast` and only those
nodes are walked, so nothing else can run. The price is computed when shown, never stored.
A missing input (no pot price, style without a price) gives None, shown as "—" - never a guess of 0.
"""
import ast
import operator

from app import settings

VARS = {"gia_chau": "Giá chậu của mẫu", "gia_kieu": "Giá kiểu trồng của mẫu",
        "so_canh": "Tổng số cành (vòi) = số cây × số vòi", "so_cay": "Tổng số cây"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
MAX_LEN = 200


def _tree(formula):
    """Parsed formula, or ValueError with a message for the admin."""
    if not formula.strip():
        raise ValueError("Công thức không được để trống")
    if len(formula) > MAX_LEN:
        raise ValueError(f"Công thức quá dài (tối đa {MAX_LEN} ký tự)")
    try:
        tree = ast.parse(formula.strip(), mode="eval")
    except SyntaxError:
        raise ValueError("Công thức viết sai. Ví dụ: gia_chau + gia_kieu * so_canh") from None
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            if n.id not in VARS:
                raise ValueError(f"Không có biến «{n.id}». Dùng: " + ", ".join(VARS))
        elif isinstance(n, ast.Constant):
            if isinstance(n.value, bool) or not isinstance(n.value, (int, float)):
                raise ValueError("Chỉ được dùng số")
        elif not isinstance(n, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Load, ast.USub, ast.UAdd, *OPS)):
            raise ValueError("Chỉ được dùng số, các biến, + - * / và dấu ngoặc")
    return tree


def check(formula):
    """Error message, or None when the formula can be saved."""
    try:
        _tree(formula)
    except ValueError as e:
        return str(e)
    return None


def _eval(n, v):
    if isinstance(n, ast.Expression):
        return _eval(n.body, v)
    if isinstance(n, ast.Constant):
        return n.value
    if isinstance(n, ast.Name):
        return v[n.id]
    if isinstance(n, ast.UnaryOp):
        x = _eval(n.operand, v)
        return -x if isinstance(n.op, ast.USub) else x
    return OPS[type(n.op)](_eval(n.left, v), _eval(n.right, v))


def compute(formula, *, pot_price, style_price, flowers, extras=()):
    """Whole-VND price, or None if an input the formula uses is missing or the formula cannot be calculated.
    flowers = [(code, spikes, plants), ...]; extras = [(code, name, money per spike or None, multiplier of the style price or None)]: multipliers scale gia_kieu, money per spike is added after the formula."""
    spikes = sum(s * p for _, s, p in flowers)
    factor = 1
    for _, _, _, f in extras:
        factor *= f or 1                                     # 'nhuộm' x2: the style price is multiplied before the formula
    values = {"gia_chau": pot_price, "gia_kieu": None if style_price is None else style_price * factor, "so_cay": sum(p for _, _, p in flowers),
              "so_canh": spikes}
    try:
        tree = _tree(formula)
        if any(isinstance(n, ast.Name) and values[n.id] is None for n in ast.walk(tree)):
            return None
        if any(price is None and f is None for _, _, price, f in extras):      # a ticked adjustment with no price yet: no guess
            return None
        return int(_eval(tree, values) + sum(price or 0 for _, _, price, _ in extras) * spikes)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def formula(conn):
    return settings.get(conn, "price_formula")


def money(n):
    """1500000 -> '1.500.000 đ'; None -> '—'."""
    return "—" if n is None else f"{n:,}".replace(",", ".") + " đ"
