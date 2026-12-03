
import datetime
import json
import os
import random
import re
import string
from typing import Any, Callable, Dict, List, Optional, Tuple
from collections import Counter
import csv
import mysql.connector
import math
import decimal
#

os.makedirs("./log/VIEW-CTE-SKIP-TEMPT", exist_ok=True)
os.makedirs("./log/VIEW_TEMPT-CTE", exist_ok=True)
os.makedirs("./log/VIEW_CTE-TEMPT", exist_ok=True)
os.makedirs("./log/CTE_TEMPT-VIEW", exist_ok=True)
os.makedirs("./log/VIEW-CTE-TEMPT", exist_ok=True)
os.makedirs("./log/ERROR", exist_ok=True)

ColumnMeta = Dict[str, Any]
QueryInfo = Dict[str, Any]

SOURCE_TYPES = [
    "basic_select",
    "where_select",
    "order_limit_select",
    "group_by_select",
    "type_specific_select",
    "distinct_select",
    "union_all_select",
    "union_select",
    "union_group_by_select",
    "in_subquery_select",
    "not_in_subquery_select",
    "exists_subquery_select",
    "not_exists_subquery_select",
    "scalar_subquery_select",
    "project_scalar_subquery_select",
    "join_select",
    "left_join_select",
    "right_join_select",
    "derived_table_select",
    "derived_join_select",
    "derived_scalar_subquery_select",
    "window_select",
    "agg_outer_select",
    "expr_agg_group_by_select",
]

FINAL_TYPES = [
    "view_basic_select",
    "view_where_select",
    "view_order_limit_select",
    "view_group_by_select",
    "view_distinct_select",
    "view_union_all_select",
    "view_union_select",
    "view_union_group_by_select",
    "view_in_subquery_select",
    "view_not_in_subquery_select",
    "view_exists_subquery_select",
    "view_not_exists_subquery_select",
    "view_scalar_subquery_select",
    "view_project_scalar_subquery_select",
    "view_self_join_select",
    "view_left_join_select",
    "view_right_join_select",
    "view_derived_table_select",
    "view_derived_join_select",
    "view_derived_scalar_subquery_select",
    "view_window_select",
    "view_agg_outer_select",
    "view_nested_in_shape_select",
    "view_case_where_shape_select",
]

def get_pair_key(source_query: Optional[QueryInfo], final_query: Optional[QueryInfo]) -> Tuple[str, str]:
    source_type = "UNKNOWN_SOURCE"
    final_type = "UNKNOWN_FINAL"

    if source_query is not None:
        source_type = (
            source_query.get("actual_type")
            or source_query.get("requested_type")
            or source_query.get("category")
            or "UNKNOWN_SOURCE"
        )

    if final_query is not None:
        final_type = (
            final_query.get("category")
            or final_query.get("actual_type")
            or "UNKNOWN_FINAL"
        )

    return source_type, final_type


def init_pair_stats() -> Dict[str, Counter]:
    return {
        "pair_total": Counter(),
        "pair_consistent": Counter(),
        "pair_inconsistent": Counter(),
        "pair_error": Counter(),
    }


def add_pair_stat(
    stats: Dict[str, Any],
    source_query: Optional[QueryInfo],
    final_query: Optional[QueryInfo],
    status: str,
) -> None:

    key = get_pair_key(source_query, final_query)

    stats["pair_total"][key] += 1

    if status == "consistent":
        stats["pair_consistent"][key] += 1
    elif status == "inconsistent":
        stats["pair_inconsistent"][key] += 1
    elif status == "error":
        stats["pair_error"][key] += 1
    else:
        raise ValueError(f"unknown pair stat status: {status}")


def merge_pair_stats(dst: Dict[str, Counter], src: Dict[str, Counter]) -> None:
    for name in ["pair_total", "pair_consistent", "pair_inconsistent", "pair_error"]:
        dst[name].update(src[name])


def write_pair_stats_csv(path: str, pair_stats: Dict[str, Counter]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "source_type",
            "final_type",
            "total",
            "consistent",
            "inconsistent",
            "error",
        ])

        for source_type in SOURCE_TYPES:
            for final_type in FINAL_TYPES:
                key = (source_type, final_type)
                writer.writerow([
                    source_type,
                    final_type,
                    pair_stats["pair_total"][key],
                    pair_stats["pair_consistent"][key],
                    pair_stats["pair_inconsistent"][key],
                    pair_stats["pair_error"][key],
                ])

        known_keys = set((s, f) for s in SOURCE_TYPES for f in FINAL_TYPES)
        all_keys = set()
        for name in ["pair_total", "pair_consistent", "pair_inconsistent", "pair_error"]:
            all_keys.update(pair_stats[name].keys())

        extra_keys = sorted(all_keys - known_keys)
        for key in extra_keys:
            writer.writerow([
                key[0],
                key[1],
                pair_stats["pair_total"][key],
                pair_stats["pair_consistent"][key],
                pair_stats["pair_inconsistent"][key],
                pair_stats["pair_error"][key],
            ])

def choose_uniform(seq):
    return random.choice(seq)

def coin_flip() -> bool:
    return random.choice([True, False])

def normalize_float(val: float) -> str:

    if math.isnan(val):
        return "__NaN__"

    if math.isinf(val):
        return "__INF__" if val > 0 else "__NEG_INF__"

    if val == 0.0:
        return "0.0"

    # Five digits after the decimal point = six significant digits.
    return f"{val:.5e}"

def normalize_value(val: Any) -> Any:
    if val is None:
        return None

    if isinstance(val, set):
        return ",".join(sorted(map(str, val)))

    if isinstance(val, (bytes, bytearray, memoryview)):
        return ("BYTES", bytes(val).hex())

    if isinstance(val, (dict, list)):
        return json.dumps(val, sort_keys=True, ensure_ascii=False, default=str)

    if isinstance(val, float):
        return ("FLOAT", normalize_float(val))

    if isinstance(val, decimal.Decimal):

        if val.is_nan():
            return ("DECIMAL", "NaN")
        if val.is_infinite():
            return ("DECIMAL", "-Infinity" if val.is_signed() else "+Infinity")
        if val == val.to_integral_value():
            return int(val)

        return ("DECIMAL", val)

    return val


def make_hashable(row: Tuple[Any, ...]) -> Tuple[Any, ...]:
    return tuple(normalize_value(val) for val in row)


def rows_to_counter(rows: List[Tuple[Any, ...]]) -> Counter:
    return Counter(make_hashable(row) for row in rows)


def quote_ident(name: str) -> str:
    return f"`{name}`"


def print_section(title: str) -> None:
    print("\n" + "=" * 24 + f" {title} " + "=" * 24)


def make_query(
    sql: str,
    category: str,
    features: Optional[List[str]] = None,
    columns_used: Optional[List[str]] = None,
    output_columns: Optional[List[ColumnMeta]] = None,
    requested_type: Optional[str] = None,
    actual_type: Optional[str] = None,
) -> QueryInfo:
    return {
        "sql": sql,
        "category": category,
        "features": features or [],
        "columns_used": columns_used or [],
        "output_columns": output_columns or [],
        "requested_type": requested_type,
        "actual_type": actual_type,
    }


def limited_add_sample(col: ColumnMeta, value: Any, limit: int = 10) -> None:
    if value is None:
        return
    col.setdefault("samples", [])
    if len(col["samples"]) < limit:
        col["samples"].append(value)


def pick_sample_or_fallback(col: ColumnMeta) -> Optional[Any]:
    samples = col.get("samples", [])
    if samples:
        return random.choice(samples)
    return None


def pick_columns(
    columns: List[ColumnMeta],
    kinds: Optional[List[str]] = None,
    min_n: int = 1,
    max_n: int = 1,
) -> List[ColumnMeta]:
    pool = columns
    if kinds is not None:
        pool = [c for c in columns if c["kind"] in kinds]

    if not pool:
        return []

    n = random.randint(min_n, min(max_n, len(pool)))
    return random.sample(pool, n)

_HEX_RE = re.compile(r"^[0-9a-fA-F]*$")

def is_hex_string_for_binary(s: str) -> bool:
    return len(s) % 2 == 0 and _HEX_RE.fullmatch(s) is not None

def sql_literal_from_sample(col: ColumnMeta, value: Any) -> Optional[str]:
    kind = col["kind"]

    if value is None:
        return "NULL"

    if isinstance(value, bytearray):
        value = bytes(value)

    if kind in ("string", "temporal", "json"):
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="replace")
        safe = str(value).replace("\\", "\\\\").replace("'", "\\'")
        return f"'{safe}'"

    if kind in ("integer", "floating", "bool"):
        return str(value)

    if kind == "binary":
        if isinstance(value, bytes):
            return f"X'{value.hex()}'"

        if isinstance(value, str):
            if is_hex_string_for_binary(value):
                return f"X'{value}'"
            return f"X'{value.encode('utf-8', errors='replace').hex()}'"

    return None


def infer_kind(col_type: str) -> str:
    t = col_type.upper().strip()

    if t.startswith(("BOOL", "BOOLEAN")):
        return "bool"

    if t.startswith("BIT"):
        return "bit"

    if t.startswith(("TINYINT", "SMALLINT", "MEDIUMINT", "INT", "INTEGER", "BIGINT")):
        return "integer"

    if t.startswith(("DECIMAL", "DEC(", "NUMERIC", "FIXED", "FLOAT", "DOUBLE", "DOUBLE PRECISION", "REAL")):
        return "floating"

    if t.startswith(("CHAR", "VARCHAR", "TINYTEXT", "TEXT", "MEDIUMTEXT", "LONGTEXT", "ENUM", "SET")):
        return "string"

    if t.startswith(("DATE", "TIME", "DATETIME", "TIMESTAMP", "YEAR")):
        return "temporal"

    if t.startswith(("BINARY", "VARBINARY", "TINYBLOB", "BLOB", "MEDIUMBLOB", "LONGBLOB")):
        return "binary"

    if t.startswith("JSON"):
        return "json"

    if t.startswith((
        "GEOMETRY", "POINT", "LINESTRING", "POLYGON",
        "MULTIPOINT", "MULTILINESTRING", "MULTIPOLYGON", "GEOMETRYCOLLECTION"
    )):
        return "geometry"

    return "unknown"

def generate_bit_info() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    m = random.randint(1, 64)
    col_type = f"BIT({m})"
    fmt = "%s"

    def gen() -> int:
        return random.randint(0, (1 << m) - 1)

    return col_type, fmt, gen, {}


def get_dynamic_decimal() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    name = random.choice(["DECIMAL", "DEC", "NUMERIC", "FIXED"])
    m = random.randint(1, 30)
    d = random.randint(0, min(m, 15))

    col_type = f"{name}({m}, {d})"
    fmt = "%s"

    def gen_value() -> str:
        int_len = m - d

        if int_len > 0:
            safe_int_len = min(int_len, 6)
            real_int_len = random.randint(1, safe_int_len)
            int_part = ''.join(random.choices(string.digits, k=real_int_len)).lstrip('0') or '0'
        else:
            int_part = "0"

        if d > 0:
            frac_len = random.randint(1, min(d, 6))
            dec_part = ''.join(random.choices(string.digits, k=frac_len))
            value = f"{int_part}.{dec_part}"
        else:
            value = int_part

        return f"-{value}" if random.choice([True, False]) else value

    return col_type, fmt, gen_value, {}


def safe_float_gen() -> float:
    return round(random.uniform(-1e6, 1e6), 6)


def safe_double_gen() -> float:
    return round(random.uniform(-1e6, 1e6), 6)

def rand_date() -> str:
    start = datetime.date(1000, 1, 1)
    end = datetime.date(9999, 12, 31)
    delta_days = (end - start).days
    return (start + datetime.timedelta(days=random.randint(0, delta_days))).strftime('%Y-%m-%d')


def rand_time() -> str:
    total_seconds = random.randint(-3020399, 3020399)
    sign = "-" if total_seconds < 0 else ""
    total_seconds = abs(total_seconds)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"


def rand_datetime() -> str:
    start = datetime.datetime(1000, 1, 1, 0, 0, 0)
    end = datetime.datetime(9999, 12, 31, 23, 59, 59)
    delta_seconds = int((end - start).total_seconds())
    return (start + datetime.timedelta(seconds=random.randint(0, delta_seconds))).strftime('%Y-%m-%d %H:%M:%S')


def rand_timestamp() -> str:
    start = datetime.datetime(1970, 1, 2, 0, 0, 0)
    end = datetime.datetime(2038, 1, 18, 23, 59, 59)
    delta_seconds = int((end - start).total_seconds())
    return (start + datetime.timedelta(seconds=random.randint(0, delta_seconds))).strftime('%Y-%m-%d %H:%M:%S')


def rand_year() -> int:
    return random.choice([0] + list(range(1901, 2156)))


def get_dynamic_char() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    m = random.randint(1, 255)
    col_type = f"CHAR({m})"
    fmt = "%s"

    def gen_value() -> str:
        length = random.choice([0, random.randint(1, m - 1) if m > 1 else 1, m])
        chars = string.ascii_letters + string.digits + " "
        return ''.join(random.choices(chars, k=length))

    return col_type, fmt, gen_value, {}

def get_dynamic_varchar() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    m = random.randint(1, 255)
    col_type = f"VARCHAR({m})"
    fmt = "%s"

    def gen_value() -> str:
        scenario = choose_uniform(["empty", "normal", "full"])
        if scenario == "empty":
            length = 0
        elif scenario == "normal":
            length = random.randint(1, max(1, m // 2))
        else:
            length = m

        chars = string.ascii_letters + string.digits + "!@#$%^&*()_+-=[]{}|;:,.<>?"
        return ''.join(random.choices(chars, k=length))

    return col_type, fmt, gen_value, {}


def get_dynamic_binary() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    m = random.randint(1, 255)
    col_type = f"BINARY({m})"
    fmt = "UNHEX(%s)"

    def gen_value() -> str:
        length = choose_uniform([
            0,
            random.randint(1, m - 1) if m > 1 else 1,
            m
        ])
        return os.urandom(length).hex() if length > 0 else ""

    return col_type, fmt, gen_value, {}


def get_dynamic_varbinary() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    m = random.randint(1, 255)
    col_type = f"VARBINARY({m})"
    fmt = "UNHEX(%s)"

    def gen_value() -> str:
        scenario = choose_uniform(["empty", "normal", "full"])
        if scenario == "empty":
            length = 0
        elif scenario == "normal":
            length = random.randint(1, max(1, m // 2))
        else:
            length = m
        return os.urandom(length).hex() if length > 0 else ""

    return col_type, fmt, gen_value, {}


def get_dynamic_enum() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    num_opts = random.randint(1, 10)
    options = [f"e{i}_{os.urandom(2).hex()}" for i in range(num_opts)]
    options_str = ", ".join([f"'{opt}'" for opt in options])
    col_type = f"ENUM({options_str})"
    fmt = "%s"

    def gen_value() -> Any:
        return random.choice(options)

    return col_type, fmt, gen_value, {"options": options}


def get_dynamic_set() -> Tuple[str, str, Callable[[], Any], Dict[str, Any]]:
    num_opts = random.randint(1, 10)
    options = [f"s{i}_{os.urandom(2).hex()}" for i in range(num_opts)]
    options_str = ", ".join([f"'{opt}'" for opt in options])
    col_type = f"SET({options_str})"
    fmt = "%s"

    def gen_value() -> str:
        scenario = choose_uniform(["empty", "random", "full"])
        if scenario == "empty":
            return ""
        elif scenario == "random":
            k = random.randint(1, num_opts - 1 if num_opts > 1 else 1)
            return ",".join(random.sample(options, k))
        else:
            return ",".join(options)

    return col_type, fmt, gen_value, {"options": options}


def generate_chaos_json() -> str:
    def _gen_random_value(depth: int) -> Any:
        if depth > 2:
            return random.choice([
                random.randint(-9999, 9999),
                round(random.uniform(-100.0, 100.0), 4),
                ''.join(random.choices(string.ascii_letters, k=5)),
                True, False, None
            ])

        node_type = choose_uniform(['dict', 'list', 'scalar'])

        if node_type == 'dict':
            return {
                f"key_{''.join(random.choices(string.ascii_lowercase, k=4))}": _gen_random_value(depth + 1)
                for _ in range(random.randint(1, 4))
            }
        if node_type == 'list':
            return [_gen_random_value(depth + 1) for _ in range(random.randint(0, 5))]
        return random.choice([
            random.randint(-100000, 100000),
            round(random.uniform(-1000.0, 1000.0), 2),
            ''.join(random.choices(string.ascii_letters + string.digits, k=random.randint(3, 15))),
            True, False, None
        ])

    return json.dumps(_gen_random_value(0), ensure_ascii=False)


def rand_coord() -> str:
    return f"{random.uniform(-179, 179):.4f} {random.uniform(-89, 89):.4f}"


def rand_point_wkt() -> str:
    return f"POINT({rand_coord()})"


def rand_linestring_wkt() -> str:
    return f"LINESTRING({rand_coord()}, {rand_coord()}, {rand_coord()})"


def rand_valid_polygon_wkt(is_multi: bool = False) -> str:
    x = round(random.uniform(-179, 179), 4)
    y = round(random.uniform(-89, 89), 4)
    d = 0.5
    p1 = f"{x} {y}"
    p2 = f"{x + d} {y}"
    p3 = f"{x + d} {y + d}"
    p4 = f"{x} {y + d}"

    if is_multi:
        return f"MULTIPOLYGON((({p1}, {p2}, {p3}, {p4}, {p1})))"
    return f"POLYGON(({p1}, {p2}, {p3}, {p4}, {p1}))"

#data type
STATIC_TYPE_MAPPINGS: Dict[str, Dict[str, Any]] = {
    "TINYINT": {"fmt": "%s", "gen": lambda: random.randint(-128, 127)},
    "BOOL": {"fmt": "%s", "gen": lambda: random.choice([True, False])},
    "BOOLEAN": {"fmt": "%s", "gen": lambda: random.choice([True, False])},
    "SMALLINT": {"fmt": "%s", "gen": lambda: random.randint(-32768, 32767)},
    "MEDIUMINT": {"fmt": "%s", "gen": lambda: random.randint(-8388608, 8388607)},
    "INT": {"fmt": "%s", "gen": lambda: random.randint(-2147483648, 2147483647)},
    "INTEGER": {"fmt": "%s", "gen": lambda: random.randint(-2147483648, 2147483647)},
    "BIGINT": {"fmt": "%s", "gen": lambda: random.randint(-2147483648, 2147483647)},
    # "BIGINT": {"fmt": "%s", "gen": lambda: random.randint(-9223372036854775808, 9223372036854775807)},
    "FLOAT": {"fmt": "%s", "gen": safe_float_gen},
    "DOUBLE": {"fmt": "%s", "gen": safe_double_gen},
    "DOUBLE PRECISION": {"fmt": "%s", "gen": safe_double_gen},
    "REAL": {"fmt": "%s", "gen": safe_double_gen},
    "DATE": {"fmt": "%s", "gen": rand_date},
    "TIME": {"fmt": "%s", "gen": rand_time},
    "DATETIME": {"fmt": "%s", "gen": rand_datetime},
    "TIMESTAMP": {"fmt": "%s", "gen": rand_timestamp},
    "YEAR": {"fmt": "%s", "gen": rand_year},
    "TINYTEXT": {"fmt": "%s", "gen": lambda: "tiny_" + ''.join(random.choices(string.ascii_letters + string.digits + "!@#$%^&*()_+-=[]{}|;:,.<>?", k=random.randint(0, 250)))},
    "TEXT": {"fmt": "%s", "gen": lambda: "text_" + ''.join(random.choices(string.ascii_letters + string.digits + "!@#$%^&*()_+-=[]{}|;:,.<>?", k=random.randint(0, 255)))},
    "MEDIUMTEXT": {"fmt": "%s", "gen": lambda: "med_" + ''.join(random.choices(string.ascii_letters + string.digits + "!@#$%^&*()_+-=[]{}|;:,.<>?", k=random.randint(0, 255)))},
    "LONGTEXT": {"fmt": "%s", "gen": lambda: "long_" + ''.join(random.choices(string.ascii_letters + string.digits + "!@#$%^&*()_+-=[]{}|;:,.<>?", k=random.randint(0, 255)))},
    "TINYBLOB": {"fmt": "UNHEX(%s)", "gen": lambda: os.urandom(random.randint(0, 50)).hex()},
    "BLOB": {"fmt": "UNHEX(%s)", "gen": lambda: os.urandom(random.randint(0, 50)).hex()},
    "MEDIUMBLOB": {"fmt": "UNHEX(%s)", "gen": lambda: os.urandom(random.randint(0, 50)).hex()},
    "LONGBLOB": {"fmt": "UNHEX(%s)", "gen": lambda: os.urandom(random.randint(0, 50)).hex()},
    "JSON": {"fmt": "%s", "gen": generate_chaos_json},
    "GEOMETRY": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: random.choice([rand_point_wkt(), rand_linestring_wkt(), rand_valid_polygon_wkt()])},
    "POINT": {"fmt": "ST_GeomFromText(%s)", "gen": rand_point_wkt},
    "LINESTRING": {"fmt": "ST_GeomFromText(%s)", "gen": rand_linestring_wkt},
    "POLYGON": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: rand_valid_polygon_wkt(False)},
    "MULTIPOINT": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: f"MULTIPOINT(({rand_coord()}), ({rand_coord()}))"},
    "MULTILINESTRING": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: f"MULTILINESTRING(({rand_coord()}, {rand_coord()}), ({rand_coord()}, {rand_coord()}))"},
    "MULTIPOLYGON": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: rand_valid_polygon_wkt(True)},
    "GEOMETRYCOLLECTION": {"fmt": "ST_GeomFromText(%s)", "gen": lambda: f"GEOMETRYCOLLECTION({rand_point_wkt()}, {rand_linestring_wkt()})"},
}


def build_join_condition_by_refs(left_ref: str, right_ref: str, kind: str) -> str:
    if kind == "string":
        return f"BINARY {left_ref} = BINARY {right_ref}"
    return f"{left_ref} <=> {right_ref}"

def _safe_numeric_exprs(name: str) -> List[str]:
    return [
        name,
        f"ABS({name})",
        f"COALESCE({name}, 0)",
        f"IFNULL({name}, 0)",
        f"NULLIF({name}, 0)",
        f"({name} / NULLIF(2, 0))",
        f"CEIL({name})",
        f"CEILING({name})",
        f"FLOOR({name})",
        f"ROUND({name}, 0)",
        f"SIGN({name})",
        f"SQRT(ABS({name}))",
        f"EXP(LEAST(GREATEST({name}, -20), 20))",
        f"LOG(ABS({name}) + 1)",
        f"LOG10(ABS({name}) + 1)",
        f"LOG2(ABS({name}) + 1)",
        f"GREATEST({name}, 0)",
        f"LEAST({name}, 100)",
        f"CASE WHEN {name} IS NULL THEN 0 ELSE {name} END",
        f"CASE WHEN {name} > 0 THEN {name} ELSE 0 END",
    ]


INTEGER_EXPR_TEMPLATES = [
    "{c}",
    "ABS({c})",
    "COALESCE({c}, 0)",
    "IFNULL({c}, 0)",
    "NULLIF({c}, 0)",
    "(CAST({c} AS SIGNED) + 1)",
    "(CAST({c} AS SIGNED) - 1)",
    "({c} / NULLIF(2, 0))",
    "CEIL({c})",
    "CEILING({c})",
    "FLOOR({c})",
    "ROUND({c}, 0)",
    "SIGN({c})",
    "SQRT(ABS(CAST({c} AS DECIMAL(65,0))))",
    "POWER(MOD(ABS(CAST({c} AS SIGNED)), 1000000000), 2)",
    "POW(MOD(ABS(CAST({c} AS SIGNED)), 1000000000), 2)",
    "EXP(LEAST(GREATEST(CAST({c} AS DOUBLE), -20), 20))",
    "LOG(ABS(CAST({c} AS DECIMAL(65,0))) + 1)",
    "LOG10(ABS(CAST({c} AS DECIMAL(65,0))) + 1)",
    "LOG2(ABS(CAST({c} AS DECIMAL(65,0))) + 1)",
    "GREATEST({c}, 0)",
    "LEAST({c}, 100)",
    "CASE WHEN {c} IS NULL THEN 0 ELSE {c} END",
    "CASE WHEN {c} > 0 THEN {c} ELSE 0 END",
    "(CAST({c} AS SIGNED) DIV 2)",
    "MOD(CAST({c} AS SIGNED), 10)",
    "(CAST({c} AS SIGNED) % 10)",
    "CAST((ABS(CAST({c} AS SIGNED)) & 15) AS SIGNED)",
    "CAST(({c} | 7) AS SIGNED)",
    "CAST(({c} ^ 3) AS SIGNED)",
    "CAST((~{c}) AS SIGNED)",
    "CAST((ABS(CAST({c} AS SIGNED)) >> 1) AS SIGNED)",
    "BIT_COUNT({c})",
    "BIN({c})",
    "OCT({c})",
    "HEX({c})",
]

DECIMAL_EXPR_TEMPLATES = [
    "CAST({c} AS DOUBLE)",
    "ABS(CAST({c} AS DOUBLE))",
    "COALESCE(CAST({c} AS DOUBLE), 0e0)",
    "IFNULL(CAST({c} AS DOUBLE), 0e0)",
    "NULLIF(CAST({c} AS DOUBLE), 0e0)",
    "ROUND(CAST({c} AS DOUBLE), 2)",
    "ROUND(CAST({c} AS DOUBLE), 0)",
    "TRUNCATE(CAST({c} AS DOUBLE), 1)",
    "SIGN(CAST({c} AS DOUBLE))",
    "CASE WHEN {c} IS NULL THEN 0e0 ELSE CAST({c} AS DOUBLE) END",
    "CASE WHEN {c} > 0 THEN CAST({c} AS DOUBLE) ELSE 0e0 END",
]

FLOAT_EXPR_TEMPLATES = [
    "{c}",
    "ABS({c})",
    "COALESCE({c}, 0)",
    "IFNULL({c}, 0)",
    "NULLIF({c}, 0)",
    "ROUND({c}, 2)",
    "ROUND({c}, 4)",
    "CEIL({c})",
    "CEILING({c})",
    "FLOOR({c})",
    "SIGN({c})",
    "TRUNCATE({c}, 2)",
    "({c} + 1)",
    "({c} - 1)",
    "({c} * 0.2)",
    "({c} / 2)",
    "SQRT(ABS({c}))",
    "EXP(LEAST(GREATEST(({c} / 10), -20), 20))",
    "LOG(ABS({c}) + 1)",
    "LOG10(ABS({c}) + 1)",
    "LOG2(ABS({c}) + 1)",
    "CASE WHEN {c} IS NULL THEN 0 ELSE {c} END",
    "CASE WHEN {c} > 0 THEN {c} ELSE 0 END",
    "GREATEST({c}, 0)",
    "LEAST({c}, 1000)",
]

STRING_EXPR_TEMPLATES = [
    "{c}",
    "COALESCE({c}, '')",
    "IFNULL({c}, '')",
    "LOWER({c})",
    "UPPER({c})",
    "LCASE({c})",
    "UCASE({c})",
    "LENGTH({c})",
    "CHAR_LENGTH({c})",
    "CHARACTER_LENGTH({c})",
    "ASCII({c})",
    "ORD({c})",
    "CONCAT({c}, '_x')",
    "CONCAT_WS('-', {c}, 'tail')",
    "LEFT({c}, 3)",
    "RIGHT({c}, 3)",
    "SUBSTRING({c}, 1, 3)",
    "SUBSTR({c}, 1, 3)",
    "MID({c}, 1, 3)",
    "TRIM({c})",
    "LTRIM({c})",
    "RTRIM({c})",
    "LPAD({c}, 5, '0')",
    "RPAD({c}, 5, 'x')",
    "REPEAT({c}, 2)",
    "REPLACE({c}, 'a', 'b')",
    "REVERSE({c})",
    "LOCATE('a', {c})",
    "INSTR({c}, 'a')",
    "POSITION('a' IN {c})",
    "SUBSTRING_INDEX({c}, ' ', 1)",
    "HEX({c})",
    "TO_BASE64({c})",
    "QUOTE({c})",
    "CHARSET({c})",
    "COLLATION({c})",
    "CASE WHEN {c} IS NULL THEN '' ELSE {c} END",
]

META_STRING_EXPR_TEMPLATES = [
    "STRCMP({c}, 'clean_dir')",
    "COERCIBILITY({c})",
]

YEAR_EXPR_TEMPLATES = [
    "{c}",
    "COALESCE({c}, 0)",
    "IFNULL({c}, 0)",
    "(CAST({c} AS SIGNED) + 1)",
    "(CAST({c} AS SIGNED) - 1)",
    "CASE WHEN {c} >= 2000 THEN {c} ELSE 2000 END",
]

TIME_EXPR_TEMPLATES = [
    "{c}",
    "TIME({c})",
    "HOUR({c})",
    "MINUTE({c})",
    "SECOND({c})",
    "MICROSECOND({c})",
    "TIME_TO_SEC({c})",
    "SEC_TO_TIME(TIME_TO_SEC({c}))",
    "ADDTIME({c}, '00:01:00')",
    "SUBTIME({c}, '00:01:00')",
    "TIME_FORMAT({c}, '%H:%i:%s')",
    "MAKETIME(HOUR({c}), MINUTE({c}), SECOND({c}))",
]

TEMPORAL_EXPR_TEMPLATES = [
    "{c}",
    "DATE({c})",
    "TIME({c})",
    "CAST(YEAR({c}) AS SIGNED)",
    "MONTH({c})",
    "DAY({c})",
    "HOUR({c})",
    "MINUTE({c})",
    "SECOND({c})",
    "MICROSECOND({c})",
    "QUARTER({c})",
    "WEEK({c})",
    "WEEKDAY({c})",
    "WEEKOFYEAR({c})",
    "DAYOFMONTH({c})",
    "DAYOFWEEK({c})",
    "DAYOFYEAR({c})",
    "DAYNAME({c})",
    "MONTHNAME({c})",
    "EXTRACT(YEAR FROM {c})",
    "EXTRACT(MONTH FROM {c})",
    "DATE_ADD({c}, INTERVAL 1 DAY)",
    "DATE_SUB({c}, INTERVAL 1 DAY)",
    "ADDDATE({c}, INTERVAL 7 DAY)",
    "SUBDATE({c}, INTERVAL 7 DAY)",
    "TIMESTAMPADD(DAY, 1, {c})",
    "DATEDIFF(DATE({c}), '2000-01-01')",
    "TO_DAYS({c})",
    "TO_SECONDS({c})",
    "UNIX_TIMESTAMP({c})",
    "FROM_UNIXTIME(UNIX_TIMESTAMP({c}))",
    "DATE_FORMAT({c}, '%Y-%m-%d')",
    "TIME_FORMAT(TIME({c}), '%H:%i:%s')",
    "LAST_DAY({c})",
    "STR_TO_DATE(DATE_FORMAT({c}, '%Y-%m-%d'), '%Y-%m-%d')",
]

BINARY_EXPR_TEMPLATES = [
    "LENGTH({c})",
    "OCTET_LENGTH({c})",
    "BIT_LENGTH({c})",
    "HEX({c})",
    "COALESCE(HEX({c}), '')",
    "TO_BASE64({c})",
]

JSON_EXPR_TEMPLATES = [
    "JSON_VALID({c})",
    "CAST(JSON_TYPE({c}) AS CHAR(32))",
    "LEFT(CAST(JSON_EXTRACT({c}, '$') AS CHAR), 1024)",
    "LEFT(CAST(JSON_EXTRACT({c}, '$[0]') AS CHAR), 1024)",
    "LEFT(CAST(JSON_EXTRACT({c}, '$.a') AS CHAR), 1024)",
    "LEFT(CAST(JSON_UNQUOTE(JSON_EXTRACT({c}, '$.a')) AS CHAR), 1024)",
    "LEFT(CAST(JSON_VALUE({c}, '$.a') AS CHAR), 1024)",
    "JSON_LENGTH({c})",
    "LEFT(CAST(JSON_KEYS({c}) AS CHAR), 1024)",
    "JSON_CONTAINS_PATH({c}, 'one', '$.a')",
    "JSON_CONTAINS({c}, JSON_QUOTE('x'), '$')",
    "LEFT(CAST(JSON_SEARCH({c}, 'one', 'x') AS CHAR), 1024)",
    "JSON_OVERLAPS({c}, JSON_OBJECT('a', 1))",
    "LEFT(CAST(JSON_SET({c}, '$.a', 1) AS CHAR), 1024)",
    "LEFT(CAST(JSON_INSERT({c}, '$.z', 9) AS CHAR), 1024)",
    "LEFT(CAST(JSON_REPLACE({c}, '$.a', 0) AS CHAR), 1024)",
    "LEFT(CAST(JSON_REMOVE({c}, '$.a') AS CHAR), 1024)",
    "LEFT(CAST(JSON_ARRAY(JSON_EXTRACT({c}, '$.a')) AS CHAR), 1024)",
    "LEFT(CAST(JSON_OBJECT('k', JSON_EXTRACT({c}, '$.a')) AS CHAR), 1024)",
    "LEFT(CAST(JSON_QUOTE(JSON_UNQUOTE(JSON_EXTRACT({c}, '$.a'))) AS CHAR), 1024)",
    "LEFT(CAST(JSON_PRETTY({c}) AS CHAR), 1024)",
]

GEOMETRY_EXPR_TEMPLATES = [
    "ST_AsText({c})",
    "ST_AsWKT({c})",
    "ST_AsBinary({c})",
    "ST_AsWKB({c})",
    "ST_AsGeoJSON({c})",
    # "ST_GeometryType({c})",
    "ST_IsValid({c})",
    # "ST_IsSimple({c})",
    # "ST_IsEmpty({c})",
    # "ST_IsClosed({c})",
    # "ST_Dimension({c})",
    "ST_SRID({c})",
]

POINT_GEOMETRY_EXPR_TEMPLATES = GEOMETRY_EXPR_TEMPLATES + [
    "ST_X({c})",
    "ST_Y({c})",
]

LINE_GEOMETRY_EXPR_TEMPLATES = GEOMETRY_EXPR_TEMPLATES + [
    "ST_Length({c})",
]

POLYGON_GEOMETRY_EXPR_TEMPLATES = GEOMETRY_EXPR_TEMPLATES + [
    "ST_Area({c})",
    "ST_Centroid({c})",
    # "ST_Envelope({c})",
]

# COLLECTION_GEOMETRY_EXPR_TEMPLATES = GEOMETRY_EXPR_TEMPLATES + [
#     "ST_NumGeometries({c})",
# ]

BOOL_EXPR_TEMPLATES = [
    "{c}",
    "NOT {c}",
    "IFNULL({c}, FALSE)",
    "COALESCE({c}, FALSE)",
    "CASE WHEN {c} THEN 1 ELSE 0 END",
    "CASE WHEN {c} IS NULL THEN FALSE ELSE {c} END",
]


def _format_templates(templates: List[str], name: str) -> List[str]:
    return [t.format(c=name) for t in templates]


def _two_col_numeric_expr(columns: List[ColumnMeta], kind: str) -> Optional[str]:
    peers = [c for c in columns if c["kind"] == kind]
    if len(peers) < 2 or random.random() >= 0.22:
        return None

    c1, c2 = random.sample(peers, 2)
    n1, n2 = quote_ident(c1["name"]), quote_ident(c2["name"])

    if kind == "integer":
        s1 = f"CAST({n1} AS SIGNED)"
        s2 = f"CAST({n2} AS SIGNED)"
        templates = [
            f"({s1} / NULLIF({s2}, 0))",
            f"GREATEST({s1}, {s2})",
            f"LEAST({s1}, {s2})",
            f"MOD({s1}, GREATEST(ABS({s2}), 1))",
            f"CAST(({n1} & {n2}) AS SIGNED)",
            f"CAST(({n1} | {n2}) AS SIGNED)",
            f"CAST(({n1} ^ {n2}) AS SIGNED)",
        ]
        return random.choice(templates)

    d1 = f"CAST({n1} AS DOUBLE)"
    d2 = f"CAST({n2} AS DOUBLE)"
    templates = [
        f"({d1} / NULLIF({d2}, 0))",
        f"GREATEST({d1}, {d2})",
        f"LEAST({d1}, {d2})",
    ]
    return random.choice(templates)


def _expr_result_kind(kind: str, expr: str) -> str:
    expr_u = expr.strip().upper()

    checks = [
        ((
            "LENGTH(", "CHAR_LENGTH(", "CHARACTER_LENGTH(", "ASCII(", "ORD(", "LOCATE(",
            "INSTR(", "POSITION(", "BIT_COUNT(", "HOUR(", "MINUTE(", "SECOND(",
            "MICROSECOND(", "YEAR(", "MONTH(", "DAY(", "QUARTER(", "WEEK(",
            "WEEKDAY(", "WEEKOFYEAR(", "DAYOFMONTH(", "DAYOFWEEK(", "DAYOFYEAR(",
            "EXTRACT(", "TO_DAYS(", "TO_SECONDS(", "UNIX_TIMESTAMP(", "TIME_TO_SEC(",
            "DATEDIFF(", "TIMESTAMPDIFF(", "JSON_VALID(", "JSON_LENGTH(",
            "JSON_CONTAINS_PATH(", "JSON_CONTAINS(", "ST_IsValid(", "ST_IsSimple(",
            "ST_IsEmpty(", "ST_IsClosed(", "ST_Dimension(", "ST_NumPoints(",
            "ST_NumGeometries(", "ST_SRID(", "JSON_OVERLAPS(", "COERCIBILITY(", "STRCMP("
        ), "integer"),
        ((
            "ABS(", "ROUND(", "TRUNCATE(", "SQRT(", "EXP(", "LOG(", "LOG10(", "LOG2(",
            "CEIL(", "CEILING(", "FLOOR(", "SIGN(", "ST_Length(", "ST_Area(",
            "ST_X(", "ST_Y("
        ), "floating"),
        ((
            "LOWER(", "UPPER(", "LCASE(", "UCASE(", "CONCAT(", "CONCAT_WS(",
            "LEFT(", "RIGHT(", "SUBSTRING(", "SUBSTR(", "MID(", "TRIM(",
            "LTRIM(", "RTRIM(", "LPAD(", "RPAD(", "REPEAT(", "REPLACE(",
            "REVERSE(", "SUBSTRING_INDEX(", "HEX(", "TO_BASE64(", "QUOTE(",
            "CHARSET(", "COLLATION(", "DATE_FORMAT(", "TIME_FORMAT(",
            "DAYNAME(", "MONTHNAME(", "JSON_TYPE(", "JSON_EXTRACT(",
            "JSON_UNQUOTE(", "JSON_VALUE(", "JSON_KEYS(", "JSON_SEARCH(",
            "JSON_SET(", "JSON_INSERT(", "JSON_REPLACE(", "JSON_REMOVE(",
            "JSON_ARRAY(", "JSON_OBJECT(", "JSON_QUOTE(", "JSON_PRETTY(",
            "ST_AsText(", "ST_AsWKT(", "ST_AsGeoJSON(", "ST_GeometryType(",
            "BIN(", "OCT("
        ), "string"),
        (("ST_AsBinary(", "ST_AsWKB("), "binary"),
        (("ST_Centroid(", "ST_Envelope("), "geometry"),
        ((
            "DATE(", "TIME(", "DATE_ADD(", "DATE_SUB(", "ADDDATE(", "SUBDATE(",
            "ADDTIME(", "SUBTIME(", "LAST_DAY(", "STR_TO_DATE(", "MAKETIME(",
            "FROM_UNIXTIME(", "SEC_TO_TIME("
        ), "temporal"),
    ]

    for prefixes, result in checks:
        if expr_u.startswith(tuple(p.upper() for p in prefixes)):
            return result
    return kind

MAX_SAFE_STR_LEN = 1024

def safe_string_ref(name: str) -> str:
    return f"LEFT(CAST({name} AS CHAR), {MAX_SAFE_STR_LEN})"

def gen_expr(col: ColumnMeta, columns: Optional[List[ColumnMeta]] = None) -> str:
    name = quote_ident(col["name"])
    kind = col["kind"]
    col_type = str(col.get("col_type", "")).upper()

    if columns is not None and kind == "integer":
        pair_expr = _two_col_numeric_expr(columns, kind)
        if pair_expr is not None:
            return pair_expr

    if kind == "integer":
        return random.choice(_format_templates(INTEGER_EXPR_TEMPLATES, name))

    if kind == "floating":
        if col_type.startswith(("DECIMAL", "DEC(", "NUMERIC", "FIXED")):
            return random.choice(_format_templates(DECIMAL_EXPR_TEMPLATES, name))
        if columns is not None:
            pair_expr = _two_col_numeric_expr(columns, kind)
            if pair_expr is not None:
                return pair_expr
        return random.choice(_format_templates(FLOAT_EXPR_TEMPLATES, name))

    if kind == "string":
        is_text_like = any(x in col_type for x in ("TEXT", "ENUM", "SET"))

        if is_text_like:
            s = safe_string_ref(name)
            templates = [
                s,
                f"COALESCE({s}, '')",
                f"IFNULL({s}, '')",
                f"LOWER({s})",
                f"UPPER({s})",
                f"LCASE({s})",
                f"UCASE({s})",
                f"LENGTH({s})",
                f"CHAR_LENGTH({s})",
                f"ASCII({s})",
                f"ORD({s})",
                f"CONCAT({s}, '_x')",
                f"LEFT({s}, 3)",
                f"RIGHT({s}, 3)",
                f"SUBSTRING({s}, 1, 3)",
                f"TRIM({s})",
                f"REPEAT({s}, 2)",
                f"REPLACE({s}, 'a', 'b')",
                f"REVERSE({s})",
                f"LOCATE('a', {s})",
                f"INSTR({s}, 'a')",
                f"HEX({s})",
                f"QUOTE({s})",
                f"CASE WHEN {name} IS NULL THEN '' ELSE {s} END",
            ]
            return random.choice(templates)

        pool = STRING_EXPR_TEMPLATES + META_STRING_EXPR_TEMPLATES
        return random.choice(_format_templates(pool, name))

    if kind == "temporal":
        if col_type == "YEAR":
            return random.choice(_format_templates(YEAR_EXPR_TEMPLATES, name))
        if col_type == "TIME":
            return random.choice(_format_templates(TIME_EXPR_TEMPLATES, name))
        return random.choice(_format_templates(TEMPORAL_EXPR_TEMPLATES, name))

    if kind == "binary":
        return random.choice(_format_templates(BINARY_EXPR_TEMPLATES, name))

    if kind == "json":
        return random.choice(_format_templates(JSON_EXPR_TEMPLATES, name))

    if kind == "geometry":
        if col_type.startswith("POINT"):
            templates = POINT_GEOMETRY_EXPR_TEMPLATES
        elif col_type.startswith(("LINESTRING", "MULTILINESTRING")):
            templates = LINE_GEOMETRY_EXPR_TEMPLATES
        elif col_type.startswith(("POLYGON", "MULTIPOLYGON")):
            templates = POLYGON_GEOMETRY_EXPR_TEMPLATES
        # elif col_type.startswith("GEOMETRYCOLLECTION"):
        #     templates = COLLECTION_GEOMETRY_EXPR_TEMPLATES
        else:
            templates = GEOMETRY_EXPR_TEMPLATES
        return random.choice(_format_templates(templates, name))

    if kind == "bool":
        return random.choice(_format_templates(BOOL_EXPR_TEMPLATES, name))

    return name


def infer_expr_kind(col: ColumnMeta, expr: str) -> str:
    col_type = str(col.get("col_type", "")).upper()
    base_kind = col["kind"]
    expr_u = expr.strip().upper()

    if col_type == "YEAR":
        return "integer"

    if expr_u.startswith("CAST("):
        if "AS SIGNED" in expr_u or "AS UNSIGNED" in expr_u:
            return "integer"
        if "AS DOUBLE" in expr_u or "AS DECIMAL" in expr_u:
            return "floating"
        if "AS CHAR" in expr_u or "AS BINARY" in expr_u:
            return "string"
        if "AS DATETIME" in expr_u or "AS DATE" in expr_u or "AS TIME" in expr_u:
            return "temporal"

    if expr_u.startswith("CASE WHEN"):
        if "THEN 1 ELSE 0" in expr_u or "THEN 0 ELSE 1" in expr_u:
            return "integer"
        if (
            "THEN TRUE" in expr_u or "ELSE TRUE" in expr_u or
            "THEN FALSE" in expr_u or "ELSE FALSE" in expr_u
        ):
            return "bool"
        return base_kind

    if expr_u.startswith((
        "JSON_OVERLAPS(",
        "JSON_VALID(",
        "JSON_LENGTH(",
        "JSON_CONTAINS_PATH(",
        "JSON_CONTAINS(",
        "STRCMP(",
        "COERCIBILITY(",
        "ST_SRID(",
    )):
        return "integer"

    return _expr_result_kind(base_kind, expr)

def infer_expr_col_type(col: ColumnMeta, expr: str, kind: str) -> str:
    expr_u = expr.strip().upper()
    src_type = str(col.get("col_type", "")).upper().strip()

    if kind == "temporal":
        
        if expr_u.startswith(("DATE(", "LAST_DAY(")):
            return "DATE"

        if expr_u.startswith(("FROM_UNIXTIME(",)):
            return "DATETIME"

        if expr_u.startswith(("TIME(", "ADDTIME(", "SUBTIME(", "MAKETIME(", "SEC_TO_TIME(")):
            return "TIME"

        if src_type == "TIME":
            return "TIME"
        if src_type == "YEAR":
            return "YEAR"
        if src_type in ("DATE", "DATETIME", "TIMESTAMP"):
            return src_type

        return "DATE"

    return kind

def gen_expr_with_alias(col: ColumnMeta, idx: int, columns: Optional[List[ColumnMeta]] = None) -> Dict[str, str]:
    expr = gen_expr(col, columns)
    alias = f"vc_{idx}"
    return {"expr": expr, "alias": alias, "kind": infer_expr_kind(col, expr), "source_col_type": str(col.get("col_type", ""))}


INTEGER_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = 0",
    "{c} <> 0",
    "{c} != 0",
    "{c} > 0",
    "{c} >= 0",
    "{c} < 100",
    "{c} <= 100",
    "{c} BETWEEN -10 AND 10",
    "{c} NOT BETWEEN -10 AND 10",
    "{c} IN (0,1,2,3)",
    "{c} NOT IN (0,1,2,3)",
    "{c} <=> NULL",
    "ABS({c}) < 1000",
    "MOD({c}, 2) = 0",
    "({c} & 1) = 1",
    "BIT_COUNT({c}) > 1",
    "GREATEST({c}, 0) = {c}",
]

FLOAT_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = 0",
    "{c} <> 0",
    "{c} > 0",
    "{c} < 100",
    "{c} BETWEEN -10 AND 10",
    "{c} NOT BETWEEN -10 AND 10",
    "ABS({c}) < 1000",
    "ROUND({c}, 2) = 0",
    "TRUNCATE({c}, 1) >= 0",
    "SIGN({c}) IN (-1,0,1)",
]

STRING_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = ''",
    "{c} = 'a'",
    "{c} <> 'clean_dir'",
    "{c} != 'clean_dir'",
    "{c} LIKE '%a%'",
    "{c} NOT LIKE '%a%'",
    "{c} LIKE '_b%'",
    "{c} REGEXP '^[0-9]+$'",
    "REGEXP_LIKE({c}, '^[A-Za-z]+$')",
    "{c} BETWEEN 'a' AND 'z'",
    "{c} NOT BETWEEN 'a' AND 'z'",
    "{c} IN ('a','b','c')",
    "{c} NOT IN ('a','b','c')",
    "LENGTH({c}) > 0",
    "CHAR_LENGTH({c}) >= 1",
    "LOCATE('a', {c}) > 0",
    "INSTR({c}, 'a') > 0",
    "ASCII({c}) > 0",
    "LOWER({c}) = {c}",
    "UPPER({c}) = {c}",
    "STRCMP({c}, 'abc') = 0",
]

YEAR_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = 2000",
    "{c} < 2030",
    "{c} > 1970",
    "{c} BETWEEN 1970 AND 2025",
    "{c} NOT BETWEEN 1970 AND 2025",
]

TIME_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = '12:00:00'",
    "{c} < '23:59:59'",
    "{c} > '00:00:00'",
    "{c} BETWEEN '08:00:00' AND '18:00:00'",
    "{c} NOT BETWEEN '08:00:00' AND '18:00:00'",
    "HOUR({c}) BETWEEN 0 AND 23",
    "MINUTE({c}) BETWEEN 0 AND 59",
    "SECOND({c}) BETWEEN 0 AND 59",
    "TIME_TO_SEC({c}) >= 0",
]

TEMPORAL_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = '2000-01-01'",
    "{c} < '2030-01-01'",
    "{c} > '1970-01-01'",
    "{c} BETWEEN '2000-01-01' AND '2025-12-31'",
    "{c} NOT BETWEEN '2000-01-01' AND '2025-12-31'",
    "YEAR({c}) >= 2000",
    "MONTH({c}) BETWEEN 1 AND 12",
    "DAY({c}) BETWEEN 1 AND 31",
    "QUARTER({c}) IN (1,2,3,4)",
    "WEEKDAY({c}) BETWEEN 0 AND 6",
    "DATE({c}) = DATE({c})",
    "TIME({c}) < '23:59:59'",
    "DATEDIFF(DATE({c}), '2000-01-01') >= 0",
]

BINARY_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "LENGTH({c}) = 0",
    "LENGTH({c}) > 0",
    "OCTET_LENGTH({c}) > 0",
    "BIT_LENGTH({c}) >= 0",
    "HEX({c}) = '00'",
    "TO_BASE64({c}) IS NOT NULL",
]

JSON_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "JSON_VALID({c}) = 1",
    "JSON_TYPE({c}) = 'OBJECT'",
    "JSON_TYPE({c}) IN ('OBJECT','ARRAY','STRING','INTEGER','DOUBLE','BOOLEAN','NULL')",
    "JSON_EXTRACT({c}, '$.a') IS NOT NULL",
    "JSON_LENGTH({c}) >= 0",
    "JSON_CONTAINS_PATH({c}, 'one', '$.a') IN (0,1)",
    "JSON_SEARCH({c}, 'one', 'x') IS NOT NULL",
]

GEOMETRY_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "ST_IsValid({c}) = 1",
    "ST_AsText({c}) IS NOT NULL",
    # "ST_IsSimple({c}) IN (0,1)",
    # "ST_IsEmpty({c}) IN (0,1)",
    # "ST_Dimension({c}) >= 0",
    "ST_SRID({c}) >= 0",
]

BOOL_PREDICATES = [
    "{c} IS NULL",
    "{c} IS NOT NULL",
    "{c} = TRUE",
    "{c} = FALSE",
    "{c} = 1",
    "{c} = 0",
    "NOT {c}",
    "IFNULL({c}, FALSE) IN (TRUE, FALSE)",
]

def temporal_family(col: ColumnMeta) -> str:
    t = str(col.get("col_type", "")).upper().strip()

    if t == "YEAR":
        return "year"
    if t == "TIME":
        return "time"
    if t.startswith(("DATE", "DATETIME", "TIMESTAMP")):
        return "date_like"
    return t

def _maybe_two_col_predicate(col: ColumnMeta, columns: List[ColumnMeta]) -> Optional[str]:
    same_kind = [c for c in columns if c["kind"] == col["kind"] and c["name"] != col["name"]]
    
    if col["kind"] == "temporal":
        same_kind = [c for c in same_kind if temporal_family(c) == temporal_family(col)]

    if not same_kind or random.random() >= 0.18:
        return None

    other = random.choice(same_kind)
    c1 = quote_ident(col["name"])
    c2 = quote_ident(other["name"])

    if col["kind"] == "geometry":
        templates = [
            f"{c1} = {c2}",
            f"{c1} <> {c2}",
            f"{c1} <=> {c2}",
        ]
        return random.choice(templates)

    if col["kind"] == "string":
        templates = [
            f"BINARY {c1} = BINARY {c2}",
            f"BINARY {c1} <> BINARY {c2}",
            f"BINARY {c1} <=> BINARY {c2}",
        ]
        return random.choice(templates)

    templates = [
        f"{c1} = {c2}",
        f"{c1} <> {c2}",
        f"{c1} <=> {c2}",
    ]

    if col["kind"] in ("integer", "floating", "temporal"):
        templates.extend([
            f"{c1} < {c2}",
            f"{c1} <= {c2}",
            f"{c1} > {c2}",
            f"{c1} >= {c2}",
        ])

    return random.choice(templates)

def is_enum_col(col: ColumnMeta) -> bool:
    return str(col.get("col_type", "")).upper().strip().startswith("ENUM(")

def is_set_col(col: ColumnMeta) -> bool:
    return str(col.get("col_type", "")).upper().strip().startswith("SET(")

def is_enum_or_set_col(col: ColumnMeta) -> bool:
    return is_enum_col(col) or is_set_col(col)


def parse_enum_set_options(col_type: str) -> List[str]:
    return re.findall(r"'([^']*)'", str(col_type))


def sql_string_literal(s: str) -> str:
    safe = str(s).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{safe}'"


def enum_set_predicates(name: str, col: ColumnMeta) -> List[str]:
    col_type = str(col.get("col_type", ""))
    options = col.get("options") or parse_enum_set_options(col_type)

    candidates = [
        f"{name} IS NULL",
        f"{name} IS NOT NULL",
        f"{name} <=> NULL",
        f"CAST({name} AS CHAR) = CAST({name} AS CHAR)",
        f"LENGTH(CAST({name} AS CHAR)) >= 0",
    ]

    if options:
        lits = [sql_string_literal(x) for x in options]

        one = random.choice(lits)
        candidates.extend([
            f"{name} = {one}",
            f"{name} <> {one}",
            f"{name} <=> {one}",
            f"CAST({name} AS CHAR) = {one}",
            f"CAST({name} AS CHAR) <> {one}",
        ])

        sample_lits = random.sample(lits, random.randint(1, min(3, len(lits))))
        candidates.extend([
            f"{name} IN ({', '.join(sample_lits)})",
            f"{name} NOT IN ({', '.join(sample_lits)})",
        ])

        if is_set_col(col):
            opt = sql_string_literal(random.choice(options))
            candidates.extend([
                f"FIND_IN_SET({opt}, {name}) >= 0",
                f"CAST({name} AS CHAR) LIKE '%s%'",
            ])

    if is_set_col(col):
        candidates.extend([
            f"{name} = ''",
            f"{name} <> ''",
        ])

    return candidates

def binary_sample_predicate(name: str, sample_literal: str) -> Optional[str]:
    if sample_literal.startswith("X'") and sample_literal.endswith("'"):
        hex_value = sample_literal[2:-1].upper()
        return f"HEX(SUBSTRING({name}, 1, 64)) = '{hex_value[:128]}'"
    return None

def gen_predicate(col: ColumnMeta, columns: Optional[List[ColumnMeta]] = None) -> str:
    name = quote_ident(col["name"])
    kind = col["kind"]
    sample = pick_sample_or_fallback(col)
    sample_literal = sql_literal_from_sample(col, sample) if sample is not None else None
    col_type = str(col.get("col_type", "")).upper()

    if columns is not None:
        pair_pred = _maybe_two_col_predicate(col, columns)
        if pair_pred is not None:
            return pair_pred

    if kind == "integer":
        candidates = _format_templates(INTEGER_PREDICATES, name)
    elif kind == "floating":
        candidates = _format_templates(FLOAT_PREDICATES, name)
    elif kind == "string":
        if is_enum_or_set_col(col):
            candidates = enum_set_predicates(name, col)
        else:
            candidates = _format_templates(STRING_PREDICATES, name)
    elif kind == "temporal":
        if col_type == "YEAR":
            candidates = _format_templates(YEAR_PREDICATES, name)
        elif col_type == "TIME":
            candidates = _format_templates(TIME_PREDICATES, name)
        else:
            candidates = _format_templates(TEMPORAL_PREDICATES, name)
    elif kind == "binary":
        candidates = _format_templates(BINARY_PREDICATES, name)
    elif kind == "json":
        candidates = _format_templates(JSON_PREDICATES, name)
    elif kind == "geometry":
        candidates = _format_templates(GEOMETRY_PREDICATES, name)
    elif kind == "bool":
        candidates = _format_templates(BOOL_PREDICATES, name)
    else:
        candidates = [f"{name} IS NULL", f"{name} IS NOT NULL"]

    if sample_literal is not None and not is_enum_or_set_col(col):
        if kind == "binary":
            p = binary_sample_predicate(name, sample_literal)
            if p is not None:
                candidates.append(p)
        else:
            candidates.append(f"{name} = {sample_literal}")

    return random.choice(candidates)


def gen_where_clause(columns: List[ColumnMeta]) -> str:
    cols = pick_columns(columns, min_n=1, max_n=min(4, len(columns)))
    if not cols:
        return "1"

    predicates = [gen_predicate(c, columns) for c in cols]

    if len(predicates) == 1:
        return predicates[0]

    mode = random.choice(["AND", "OR", "MIX"])
    if mode == "AND":
        return " AND ".join(f"({p})" for p in predicates)
    if mode == "OR":
        return " OR ".join(f"({p})" for p in predicates)
    if len(predicates) == 2:
        return f"({predicates[0]}) AND NOT ({predicates[1]})"
    if len(predicates) == 3:
        return f"(({predicates[0]}) AND ({predicates[1]})) OR ({predicates[2]})"
    return f"(({predicates[0]}) AND ({predicates[1]})) OR (({predicates[2]}) AND NOT ({predicates[3]}))"

def is_decimal_type(col_type: str) -> bool:
    return str(col_type).upper().strip().startswith(
        ("DECIMAL", "DEC(", "NUMERIC", "FIXED")
    )

def gen_group_key_expr(col: ColumnMeta) -> str:
    name = quote_ident(col["name"])
    col_type = str(col.get("col_type", "")).upper()
    kind = col["kind"]

    if kind == "integer":
        return random.choice([name, f"ABS({name})", f"MOD({name}, 10)", f"({name} DIV 10)", f"SIGN({name})"])
    if kind == "floating":
        x = f"CAST({name} AS DOUBLE)" if is_decimal_type(col_type) else name
        return random.choice([
            x,
            f"ROUND({x}, 0)",
            f"ROUND({x}, 1)",
            f"SIGN({x})",
        ])

    if kind == "string":
        s = f"LEFT(CAST({name} AS CHAR), 1024)"
        return random.choice([
            s,
            f"LOWER({s})",
            f"UPPER({s})",
            f"LEFT({s}, 3)",
            f"RIGHT({s}, 3)",
            f"CHAR_LENGTH({s})",
            f"SUBSTRING({s}, 1, 2)",
        ])

    if kind == "temporal":
        if col_type == "TIME":
            return random.choice([name, f"HOUR({name})", f"MINUTE({name})", f"SECOND({name})"])
        if col_type == "YEAR":
            return name
        return random.choice([name, f"DATE({name})", f"CAST(YEAR({name}) AS SIGNED)", f"MONTH({name})", f"DAY({name})", f"HOUR({name})", f"WEEKDAY({name})", f"QUARTER({name})"])
    if kind == "json":
        return random.choice([
            f"CAST(JSON_TYPE({name}) AS CHAR(32))",
            f"JSON_LENGTH({name})",
        ])
    # if kind == "geometry":
    #     return random.choice([f"ST_Dimension({name})"],)
        # return random.choice([f"ST_GeometryType({name})", f"ST_Dimension({name})"])
    return name


def gen_agg_exprs(agg_col: ColumnMeta) -> List[str]:
    agg_name = quote_ident(agg_col["name"])
    kind = agg_col["kind"]
    col_type = str(agg_col.get("col_type", "")).upper()

    exprs = [f"COUNT(*)", f"COUNT({agg_name})", f"COUNT(DISTINCT {agg_name})"]

    if kind == "integer":
        as_signed = f"CAST({agg_name} AS SIGNED)"
        as_double = f"CAST({agg_name} AS DOUBLE)"

        exprs.extend([
            f"MIN({agg_name})",
            f"MAX({agg_name})",
            f"SUM({as_double})",
            f"AVG({as_double})",
            f"STD({as_double})",
            f"STDDEV({as_double})",
            f"STDDEV_POP({as_double})",
            f"STDDEV_SAMP({as_double})",
            f"VARIANCE({as_double})",
            f"VAR_POP({as_double})",
            f"VAR_SAMP({as_double})",
        ])
        
    elif kind == "floating":
        as_double = f"CAST({agg_name} AS DOUBLE)"
        exprs.extend([
            f"MIN({agg_name})",
            f"MAX({agg_name})",
            f"SUM({as_double})",
            f"AVG({as_double})",
            f"STD({as_double})",
            f"STDDEV({as_double})",
            f"STDDEV_POP({as_double})",
            f"STDDEV_SAMP({as_double})",
            f"VARIANCE({as_double})",
            f"VAR_POP({as_double})",
            f"VAR_SAMP({as_double})",
        ])


    elif kind == "string":
        safe_str_32 = f"LEFT(CAST({agg_name} AS CHAR), 32)"
        safe_str_1024 = f"LEFT(CAST({agg_name} AS CHAR), {MAX_SAFE_STR_LEN})"
        exprs.extend([
            f"MIN({safe_str_1024})",
            f"MAX({safe_str_1024})",
            f"GROUP_CONCAT({safe_str_32} ORDER BY {safe_str_32} SEPARATOR ',')",
            f"GROUP_CONCAT(DISTINCT {safe_str_32} ORDER BY {safe_str_32} SEPARATOR ',')",
        ])

    elif kind == "temporal":
        safe_tmp = f"LEFT(CAST({agg_name} AS CHAR(64)), 32)"
        if col_type == "TIMESTAMP":
            exprs.extend([
                f"MIN(CAST({agg_name} AS DATETIME))",
                f"MAX(CAST({agg_name} AS DATETIME))",
                f"GROUP_CONCAT({safe_tmp} ORDER BY {safe_tmp} SEPARATOR ',')",
                f"GROUP_CONCAT(DISTINCT {safe_tmp} ORDER BY {safe_tmp} SEPARATOR ',')",
            ])
        else:
            exprs.extend([
                f"MIN({agg_name})",
                f"MAX({agg_name})",
                f"GROUP_CONCAT({safe_tmp} ORDER BY {safe_tmp} SEPARATOR ',')",
                f"GROUP_CONCAT(DISTINCT {safe_tmp} ORDER BY {safe_tmp} SEPARATOR ',')",
            ])

    else:
        exprs.extend([
            f"MIN({agg_name})",
            f"MAX({agg_name})",
        ])

    return exprs

def stable_text_expr_for_col(col: ColumnMeta) -> str:
    name = quote_ident(col["name"])
    kind = col["kind"]

    if kind == "binary":
        raw = f"HEX({name})"
    elif kind == "geometry":
        raw = f"HEX(ST_AsWKB({name}))"
    elif kind == "json":
        raw = f"LEFT(CAST({name} AS CHAR), {MAX_SAFE_STR_LEN})"
    elif kind == "string":
        raw = f"HEX(CAST(LEFT(CAST({name} AS CHAR), {MAX_SAFE_STR_LEN}) AS BINARY))"
    elif kind == "temporal":
        raw = f"CAST({name} AS CHAR(64))"
    elif kind == "bit":
        raw = f"CAST({name} AS UNSIGNED)"
    else:
        raw = f"CAST({name} AS CHAR(255))"

    return f"COALESCE({raw}, '__SQL_NULL__')"


def stable_order_clause_for_columns(columns: List[ColumnMeta]) -> str:
    parts = [stable_text_expr_for_col(c) for c in columns]
    return ", ".join(parts) if parts else "1"


def stable_value_text_expr(expr: str, kind: str) -> str:
    if kind == "bit":
        return f"COALESCE(CAST(CAST({expr} AS UNSIGNED) AS CHAR(64)), '__SQL_NULL__')"

    if kind in ("integer", "bool"):
        return f"COALESCE(CAST(CAST({expr} AS SIGNED) AS CHAR(64)), '__SQL_NULL__')"

    if kind == "floating":
        return f"COALESCE(CAST(CAST({expr} AS DOUBLE) AS CHAR(128)), '__SQL_NULL__')"

    if kind in ("json", "string"):
        return f"COALESCE(LEFT(CAST({expr} AS CHAR), 1024), '__SQL_NULL__')"

    if kind == "geometry":
        return f"COALESCE(HEX(ST_AsWKB({expr})), '__SQL_NULL__')"

    if kind == "binary":
        return f"COALESCE(HEX({expr}), '__SQL_NULL__')"

    return f"COALESCE(CAST({expr} AS CHAR(512)), '__SQL_NULL__')"

def gen_shape_agg_expr(columns: List[ColumnMeta]) -> Tuple[str, List[str], str]:
    agg_col = random.choice(columns)
    agg_name = quote_ident(agg_col["name"])
    kind = agg_col["kind"]
    col_type = str(agg_col.get("col_type", "")).upper().strip()

    exprs: List[Tuple[str, List[str], str]] = [
        (f"COUNT({agg_name})", [agg_col["name"]], "count_any"),
    ]

    
    if kind not in ("json", "geometry"):
        exprs.append(
            (f"COUNT(DISTINCT {agg_name})", [agg_col["name"]], "count_distinct_any")
        )

    if kind in ("integer", "floating", "temporal", "string", "binary", "bit", "bool"):
        min_expr = f"MIN({agg_name})"
        max_expr = f"MAX({agg_name})"

        if kind == "string":
            safe_agg = f"LEFT(CAST({agg_name} AS CHAR), {MAX_SAFE_STR_LEN})"
            min_expr = f"MIN({safe_agg})"
            max_expr = f"MAX({safe_agg})"

        if kind == "temporal" and col_type == "TIMESTAMP":
            min_expr = f"MIN(CAST({agg_name} AS DATETIME))"
            max_expr = f"MAX(CAST({agg_name} AS DATETIME))"

        exprs.extend([
            (min_expr, [agg_col["name"]], "min_any"),
            (max_expr, [agg_col["name"]], "max_any"),
        ])

    if kind in ("integer", "floating", "bit", "bool"):
        safe_num_expr = f"CAST({agg_name} AS DOUBLE)"
        exprs.extend([
            (f"AVG({safe_num_expr})", [agg_col["name"]], "avg_shape"),
            (f"SUM({safe_num_expr})", [agg_col["name"]], "sum_shape"),
            (f"STD({safe_num_expr})", [agg_col["name"]], "std_shape"),
            (f"STDDEV({safe_num_expr})", [agg_col["name"]], "stddev_shape"),
            (f"STDDEV_POP({safe_num_expr})", [agg_col["name"]], "stddev_pop_shape"),
            (f"STDDEV_SAMP({safe_num_expr})", [agg_col["name"]], "stddev_samp_shape"),
            (f"VARIANCE({safe_num_expr})", [agg_col["name"]], "variance_shape"),
            (f"VAR_POP({safe_num_expr})", [agg_col["name"]], "var_pop_shape"),
            (f"VAR_SAMP({safe_num_expr})", [agg_col["name"]], "var_samp_shape"),
        ])

    if kind in ("integer", "bit", "bool"):
        safe_bit_expr = f"CAST({agg_name} AS UNSIGNED)"
        exprs.extend([
            (f"BIT_AND({safe_bit_expr})", [agg_col["name"]], "bit_and_shape"),
            (f"BIT_OR({safe_bit_expr})", [agg_col["name"]], "bit_or_shape"),
            (f"BIT_XOR({safe_bit_expr})", [agg_col["name"]], "bit_xor_shape"),
        ])

    value_expr = agg_name

    if kind == "string":
        value_expr = f"LEFT(CAST({agg_name} AS CHAR), {MAX_SAFE_STR_LEN})"
    elif kind == "json":
        value_expr = f"LEFT(CAST({agg_name} AS CHAR), {MAX_SAFE_STR_LEN})"
    elif kind == "temporal" and col_type == "YEAR":
        value_expr = agg_name

    order_clause = stable_order_clause_for_columns(columns)
    value_text = stable_value_text_expr(value_expr, kind)

    det_json_array = (
        "CONCAT("
        "'[', "
        f"COALESCE(GROUP_CONCAT(JSON_QUOTE({value_text}) "
        f"ORDER BY {order_clause} SEPARATOR ','), ''), "
        "']'"
        ")"
    )

    exprs.append(
        (
            det_json_array,
            [agg_col["name"]],
            "det_json_arrayagg_shape",
        )
    )

    if len(columns) >= 2:
        key_col = random.choice([c for c in columns if c["name"] != agg_col["name"]] or columns)
        key_name = quote_ident(key_col["name"])
        key_kind = key_col["kind"]

        key_col_type = str(key_col.get("col_type", "")).upper().strip()

        if key_kind == "bit":
            key_expr_raw = f"CAST(CAST({key_name} AS UNSIGNED) AS CHAR(64))"
        elif key_kind == "binary":
            key_expr_raw = f"HEX({key_name})"
        elif key_kind == "geometry":
            key_expr_raw = f"HEX(ST_AsWKB({key_name}))"
        elif key_kind == "json":
            key_expr_raw = f"LEFT(CAST({key_name} AS CHAR), {MAX_SAFE_STR_LEN})"
        elif key_kind == "string":
            key_expr_raw = f"HEX(CAST(LEFT(CAST({key_name} AS CHAR), {MAX_SAFE_STR_LEN}) AS BINARY))"
        elif key_kind == "temporal" and key_col_type == "YEAR":
            key_expr_raw = f"CAST({key_name} AS CHAR(4))"
        elif key_kind == "temporal":
            key_expr_raw = f"CAST({key_name} AS CHAR(64))"
        elif key_kind in ("integer", "bool"):
            key_expr_raw = f"CAST(CAST({key_name} AS SIGNED) AS CHAR(64))"
        elif key_kind == "floating":
            key_expr_raw = f"CAST(CAST({key_name} AS DOUBLE) AS CHAR(128))"
        else:
            key_expr_raw = f"CAST({key_name} AS CHAR(255))"

        key_text = f"COALESCE({key_expr_raw}, '__NULL_KEY__')"

        stable_key = f"CONCAT({key_text}, '#', {value_text})"

        pair_expr = (
            "CONCAT("
            f"JSON_QUOTE({stable_key}), "
            "':', "
            f"JSON_QUOTE({value_text})"
            ")"
        )

        det_json_object = (
            "CONCAT("
            "'{', "
            f"COALESCE(GROUP_CONCAT({pair_expr} "
            f"ORDER BY {order_clause} SEPARATOR ','), ''), "
            "'}'"
            ")"
        )

        exprs.append(
            (
                det_json_object,
                [key_col["name"], agg_col["name"]],
                "det_json_objectagg_shape",
            )
        )

    return random.choice(exprs)


def gen_source_expr_agg_group_by(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [
        c for c in columns
        if c["kind"] in ("integer", "floating", "string", "temporal", "bool", "bit", "binary", "json", "geometry")
    ]

    if not group_candidates:
        q = gen_select_group_by(table_name, columns)
        return make_query(
            sql=q["sql"],
            category="source_query_for_view",
            features=["view_source", "expr_agg_group_by_select", "fallback", "group_by_select"],
            columns_used=q.get("columns_used", []),
            output_columns=[],
            requested_type="expr_agg_group_by_select",
            actual_type="group_by_select",
        )

    group_cols = random.sample(group_candidates, random.randint(1, min(2, len(group_candidates))))
    agg_expr, used_cols, agg_feature = gen_shape_agg_expr(columns)

    select_items = [f"{agg_expr} AS {quote_ident('vc_0')}"]
    group_aliases = []

    for idx, col in enumerate(group_cols, start=1):
        alias = f"vc_{idx}"
        select_items.append(f"{quote_ident(col['name'])} AS {quote_ident(alias)}")
        group_aliases.append(quote_ident(alias))
        used_cols.append(col["name"])

    sql = (
        f"SELECT {', '.join(select_items)} "
        f"FROM {quote_ident(table_name)} "
        f"GROUP BY {', '.join(group_aliases)}"
    )

    return make_query(
        sql=sql,
        category="source_query_for_view",
        features=[
            "view_source",
            "expr_agg_group_by_select",
            "aggregate",
            "group_by",
            "similar_log_shape",
            agg_feature,
        ],
        columns_used=list(dict.fromkeys(used_cols)),
        output_columns=[],
        requested_type="expr_agg_group_by_select",
        actual_type="expr_agg_group_by_select",
    )



def gen_having_clause(agg_col: Optional[ColumnMeta]) -> str:
    if agg_col is None:
        return random.choice([
            "COUNT(*) >= 1",
            "COUNT(*) > 0",
            "COUNT(*) BETWEEN 1 AND 100",
        ])

    agg_name = quote_ident(agg_col["name"])
    kind = agg_col["kind"]
    col_type = str(agg_col.get("col_type", "")).upper()

    candidates = [
        "COUNT(*) >= 1",
        "COUNT(*) > 0",
        "COUNT(*) BETWEEN 1 AND 100",
        f"COUNT({agg_name}) >= 0",
        f"COUNT(DISTINCT {agg_name}) >= 0",
    ]

    if kind == "temporal" and col_type == "TIMESTAMP":
        dt = f"CAST({agg_name} AS DATETIME)"
        candidates.extend([
            f"MIN({dt}) IS NOT NULL",
            f"MAX({dt}) IS NOT NULL",
            f"MIN({dt}) <= MAX({dt})",
        ])
    else:
        candidates.extend([
            f"MIN({agg_name}) IS NOT NULL",
            f"MAX({agg_name}) IS NOT NULL",
        ])

        if kind in ("string", "temporal"):
            candidates.append(f"MIN({agg_name}) <= MAX({agg_name})")

    if kind == "integer":
        candidates.extend([
            f"SUM(CAST({agg_name} AS DOUBLE)) >= 0",
            f"AVG(CAST({agg_name} AS DOUBLE)) >= 0",
            f"STDDEV(CAST({agg_name} AS DOUBLE)) >= 0",
        ])
    elif kind == "floating":
        candidates.extend([
            f"SUM(CAST({agg_name} AS DOUBLE)) >= 0",
            f"AVG(CAST({agg_name} AS DOUBLE)) >= 0",
            f"STDDEV(CAST({agg_name} AS DOUBLE)) >= 0",
        ])

    return random.choice(candidates)

def gen_composite_having_clause(agg_col: Optional[ColumnMeta]) -> str:
    parts = [gen_having_clause(agg_col) for _ in range(random.randint(1, 3))]
    if len(parts) == 1:
        return parts[0]

    mode = random.choice(["AND", "OR", "MIX"])
    if mode == "AND":
        return " AND ".join(f"({p})" for p in parts)
    if mode == "OR":
        return " OR ".join(f"({p})" for p in parts)
    if len(parts) == 2:
        return f"({parts[0]}) AND NOT ({parts[1]})"
    return f"(({parts[0]}) AND ({parts[1]})) OR ({parts[2]})"


def gen_group_key_exprs(columns: List[ColumnMeta], max_keys: int = 2) -> List[Tuple[ColumnMeta, str]]:
    if not columns:
        return []
    key_count = random.randint(1, min(max_keys, len(columns)))
    chosen = random.sample(columns, key_count)
    return [(col, gen_group_key_expr(col)) for col in chosen]


def gen_limit_clause(limit_n: Optional[int] = None) -> Tuple[str, List[str]]:
    n = random.randint(0, 20) if limit_n is None else limit_n
    if random.random() < 0.5:
        offset = random.randint(0, 20)
        return f"LIMIT {offset}, {n}", ["limit", "offset"]
    return f"LIMIT {n}", ["limit"]

def _dedupe_keep_order(items: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def dedup_features(features: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for f in features:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out

def build_stable_order_parts(
    primary_parts: List[str],
    tie_exprs: List[str],
    default_direction: str = "ASC",
) -> List[str]:
    parts = list(primary_parts)
    base_exprs = []
    for item in tie_exprs:
        item = item.strip()
        if item:
            base_exprs.append(f"{item} {default_direction}")
    return _dedupe_keep_order(parts + base_exprs)

def wrap_order_ref_for_kind(ref: str, kind: str) -> str:
    if kind == "string":
        return f"BINARY {ref}"
    if kind == "bit":
        return f"CAST({ref} AS UNSIGNED)"
    if kind == "geometry":
        return f"HEX(ST_AsWKB({ref}))"
    if kind == "json":
        return f"CAST({ref} AS CHAR(1024))"
    if kind == "binary":
        return f"HEX({ref})"
    return ref


def build_stable_order_parts_from_aliases(
    primary_aliases: List[Tuple[str, str, str]],   # (alias, kind, direction)
    tie_aliases: List[Tuple[str, str]],            # (alias, kind)
    default_direction: str = "ASC",
) -> List[str]:
    parts: List[str] = []

    for alias, kind, direction in primary_aliases:
        ref = wrap_order_ref_for_kind(quote_ident(alias), kind)
        parts.append(f"{ref} {direction}")

    for alias, kind in tie_aliases:
        ref = wrap_order_ref_for_kind(quote_ident(alias), kind)
        parts.append(f"{ref} {default_direction}")

    return _dedupe_keep_order(parts)


def build_expr_alias_infos(
    select_cols: List[ColumnMeta],
    all_columns: List[ColumnMeta],
    alias_prefix: str,
) -> List[Dict[str, str]]:
    infos: List[Dict[str, str]] = []

    for idx, col in enumerate(select_cols):
        expr = gen_expr(col, all_columns)
        kind = infer_expr_kind(col, expr)
        infos.append({
            "expr": expr,
            "alias": f"{alias_prefix}_{idx}",
            "kind": kind,
        })

    return infos

ORDERABLE_KINDS = ("integer", "floating", "string", "temporal", "bool", "binary", "bit", "geometry", "json")

def build_deterministic_order_parts(
    columns: List[ColumnMeta],
    refs: Optional[List[Optional[str]]] = None,
) -> List[str]:
    refs = refs or [None]
    parts: List[str] = []

    for ref in refs:
        for col in columns:
            if col["kind"] not in ORDERABLE_KINDS:
                continue

            expr = qualified_name(ref, col["name"]) if ref else quote_ident(col["name"])

            if col["kind"] == "string":
                parts.append(f"BINARY {expr} ASC")
            elif col["kind"] == "bit":
                parts.append(f"CAST({expr} AS UNSIGNED) ASC")
            elif col["kind"] == "geometry":
                parts.append(f"HEX(ST_AsWKB({expr})) ASC")
            elif col["kind"] == "json":
                parts.append(f"CAST({expr} AS CHAR(1024)) ASC")
            elif col["kind"] == "binary":
                parts.append(f"HEX({expr}) ASC")
            else:
                parts.append(f"{expr} ASC")

    return _dedupe_keep_order(parts)


def build_order_by_clause(columns: List[ColumnMeta], refs: Optional[List[Optional[str]]] = None) -> str:
    order_parts = build_deterministic_order_parts(columns, refs)
    if not order_parts:
        return ""
    return " ORDER BY " + ", ".join(order_parts)


def replace_all_view_refs(sql: str, view_name: str, target_name: str) -> str:
    pattern = re.compile(
        rf'(?P<kw>\bFROM\b|\bJOIN\b)\s+{re.escape(quote_ident(view_name))}(?=\s|[,);]|$)',
        flags=re.IGNORECASE,
    )
    return pattern.sub(lambda m: f"{m.group('kw')} {quote_ident(target_name)}", sql)


def replace_view_refs_sequential(sql: str, view_name: str, target_names: List[str]) -> str:
    pattern = re.compile(
        rf'(?P<kw>\bFROM\b|\bJOIN\b)\s+{re.escape(quote_ident(view_name))}(?=\s|[,);]|$)',
        flags=re.IGNORECASE,
    )

    idx = 0

    def repl(m):
        nonlocal idx
        if idx >= len(target_names):
            raise ValueError(
                f"more than {len(target_names)} references to {view_name} in SQL: {sql}"
            )
        target = target_names[idx]
        idx += 1
        return f"{m.group('kw')} {quote_ident(target)}"

    new_sql = pattern.sub(repl, sql)

    if idx != len(target_names):
        raise ValueError(
            f"expected {len(target_names)} references to {view_name}, got {idx}: {sql}"
        )

    return new_sql

def count_view_refs(sql: str, view_name: str) -> int:
    pattern = re.compile(
        rf'(\bFROM\b|\bJOIN\b)\s+{re.escape(quote_ident(view_name))}(?=\s|[,);]|$)',
        flags=re.IGNORECASE,
    )
    return len(pattern.findall(sql))

def qualified_name(alias: str, col_name: str) -> str:
    return f"{quote_ident(alias)}.{quote_ident(col_name)}"


def gen_expr_on_ref(col: ColumnMeta, ref: str) -> str:
    name = qualified_name(ref, col["name"])
    kind = col["kind"]
    col_type = str(col.get("col_type", "")).upper()

    if kind == "integer":
        return random.choice(_format_templates(INTEGER_EXPR_TEMPLATES, name))

    if kind == "floating":
        if col_type.startswith(("DECIMAL", "DEC(", "NUMERIC", "FIXED")):
            return random.choice(_format_templates(DECIMAL_EXPR_TEMPLATES, name))
        return random.choice(_format_templates(FLOAT_EXPR_TEMPLATES, name))

    if kind == "string":
        is_text_like = any(x in col_type for x in ("TEXT", "ENUM", "SET"))

        if is_text_like:
            s = safe_string_ref(name)
            templates = [
                s,
                f"COALESCE({s}, '')",
                f"IFNULL({s}, '')",
                f"LOWER({s})",
                f"UPPER({s})",
                f"LCASE({s})",
                f"UCASE({s})",
                f"LENGTH({s})",
                f"CHAR_LENGTH({s})",
                f"ASCII({s})",
                f"ORD({s})",
                f"CONCAT({s}, '_x')",
                f"LEFT({s}, 3)",
                f"RIGHT({s}, 3)",
                f"SUBSTRING({s}, 1, 3)",
                f"TRIM({s})",
                f"REPEAT({s}, 2)",
                f"REPLACE({s}, 'a', 'b')",
                f"REVERSE({s})",
                f"LOCATE('a', {s})",
                f"INSTR({s}, 'a')",
                f"HEX({s})",
                f"QUOTE({s})",
                f"CASE WHEN {name} IS NULL THEN '' ELSE {s} END",
            ]
            return random.choice(templates)

        pool = STRING_EXPR_TEMPLATES + META_STRING_EXPR_TEMPLATES
        return random.choice(_format_templates(pool, name))

    if kind == "temporal":
        if col_type == "YEAR":
            return random.choice(_format_templates(YEAR_EXPR_TEMPLATES, name))
        if col_type == "TIME":
            return random.choice(_format_templates(TIME_EXPR_TEMPLATES, name))
        return random.choice(_format_templates(TEMPORAL_EXPR_TEMPLATES, name))

    if kind == "binary":
        return random.choice(_format_templates(BINARY_EXPR_TEMPLATES, name))

    if kind == "json":
        return random.choice(_format_templates(JSON_EXPR_TEMPLATES, name))

    if kind == "geometry":
        if col_type.startswith("POINT"):
            templates = POINT_GEOMETRY_EXPR_TEMPLATES
        elif col_type.startswith(("LINESTRING", "MULTILINESTRING")):
            templates = LINE_GEOMETRY_EXPR_TEMPLATES
        elif col_type.startswith(("POLYGON", "MULTIPOLYGON")):
            templates = POLYGON_GEOMETRY_EXPR_TEMPLATES
        # elif col_type.startswith("GEOMETRYCOLLECTION"):
        #     templates = COLLECTION_GEOMETRY_EXPR_TEMPLATES
        else:
            templates = GEOMETRY_EXPR_TEMPLATES
        return random.choice(_format_templates(templates, name))

    if kind == "bool":
        return random.choice(_format_templates(BOOL_EXPR_TEMPLATES, name))

    return name


def gen_predicate_on_ref(col: ColumnMeta, ref: str) -> str:
    name = qualified_name(ref, col["name"])
    kind = col["kind"]
    col_type = str(col.get("col_type", "")).upper()

    if kind == "integer":
        candidates = _format_templates(INTEGER_PREDICATES, name)
    elif kind == "floating":
        candidates = _format_templates(FLOAT_PREDICATES, name)
    elif kind == "string":
        if is_enum_or_set_col(col):
            candidates = enum_set_predicates(name, col)
        else:
            candidates = _format_templates(STRING_PREDICATES, name)
    elif kind == "temporal":
        if col_type == "YEAR":
            candidates = _format_templates(YEAR_PREDICATES, name)
        elif col_type == "TIME":
            candidates = _format_templates(TIME_PREDICATES, name)
        else:
            candidates = _format_templates(TEMPORAL_PREDICATES, name)
    elif kind == "binary":
        candidates = _format_templates(BINARY_PREDICATES, name)
    elif kind == "json":
        candidates = _format_templates(JSON_PREDICATES, name)
    elif kind == "geometry":
        candidates = _format_templates(GEOMETRY_PREDICATES, name)
    elif kind == "bool":
        candidates = _format_templates(BOOL_PREDICATES, name)
    else:
        candidates = [f"{name} IS NULL", f"{name} IS NOT NULL"]

    return random.choice(candidates)


def build_join_condition(left_alias: str, right_alias: str, col: ColumnMeta) -> str:
    l = qualified_name(left_alias, col["name"])
    r = qualified_name(right_alias, col["name"])
    kind = col["kind"]
    if kind == "string":
        return f"BINARY {l} = BINARY {r}"
    return f"{l} <=> {r}"


def infer_agg_expr_kind(agg_col: Optional[ColumnMeta], agg_expr: str) -> str:
    expr = agg_expr.upper()

    if expr.startswith(("COUNT(", "BIT_AND(", "BIT_OR(", "BIT_XOR(")):
        return "integer"

    if expr.startswith((
        "SUM(", "AVG(", "STD(", "STDDEV(", "STDDEV_POP(", "STDDEV_SAMP(",
        "VARIANCE(", "VAR_POP(", "VAR_SAMP("
    )):
        return "floating"

    if expr.startswith("GROUP_CONCAT("):
        return "string"

    if expr.startswith(("MIN(", "MAX(")) and agg_col is not None:
        if str(agg_col.get("col_type", "")).upper().strip() == "YEAR":
            return "integer"
        return agg_col["kind"]

    return agg_col["kind"] if agg_col is not None else "integer"




DERIVED_SAFE_KINDS = ("integer", "floating", "string", "temporal", "bool")


def get_safe_derived_cols(columns: List[ColumnMeta]) -> List[ColumnMeta]:
    return [c for c in columns if c["kind"] in DERIVED_SAFE_KINDS]


def gen_expr_for_derived(col: ColumnMeta, columns: List[ColumnMeta]) -> str:
    name = quote_ident(col["name"])
    kind = col["kind"]

    if kind == "integer":
        templates = [
            "{c}",
            "ABS({c})",
            "COALESCE({c}, 0)",
            "IFNULL({c}, 0)",
            "NULLIF({c}, 0)",
            "(CAST({c} AS SIGNED) + 1)",
            "(CAST({c} AS SIGNED) - 1)",
            "ROUND({c}, 0)",
            "SIGN({c})",
            "GREATEST({c}, 0)",
            "LEAST({c}, 100)",
        ]
        return random.choice(_format_templates(templates, name))

    if kind == "floating":
        x = f"CAST({name} AS DOUBLE)"
        templates = [
            x,
            f"ABS({x})",
            f"COALESCE({x}, 0e0)",
            f"IFNULL({x}, 0e0)",
            f"NULLIF({x}, 0e0)",
            f"ROUND({x}, 2)",
            f"ROUND({x}, 4)",
            f"CEIL({x})",
            f"FLOOR({x})",
            f"SIGN({x})",
            f"TRUNCATE({x}, 2)",
            f"({x} + 1e0)",
            f"({x} - 1e0)",
            f"({x} / 2e0)",
            f"SQRT(ABS({x}))",
            f"GREATEST({x}, 0e0)",
            f"LEAST({x}, 1000e0)",
        ]
        return random.choice(templates)

    if kind == "string":
        s = f"LEFT(CAST({name} AS CHAR), 1024)"
        templates = [
            s,
            f"COALESCE({s}, '')",
            f"IFNULL({s}, '')",
            f"LOWER({s})",
            f"UPPER({s})",
            f"LENGTH({s})",
            f"CHAR_LENGTH({s})",
            f"CONCAT({s}, '_x')",
            f"LEFT({s}, 3)",
            f"RIGHT({s}, 3)",
            f"SUBSTRING({s}, 1, 3)",
            f"TRIM({s})",
            f"REPLACE({s}, 'a', 'b')",
            f"REVERSE({s})",
            f"LOCATE('a', {s})",
            f"INSTR({s}, 'a')",
            f"QUOTE({s})",
        ]
        return random.choice(templates)

    if kind == "temporal":
        col_type = str(col.get("col_type", "")).upper().strip()

        if col_type == "YEAR":
            templates = YEAR_EXPR_TEMPLATES

        elif col_type == "TIME":
            templates = [
                "{c}",
                "TIME({c})",
                "HOUR({c})",
                "MINUTE({c})",
                "SECOND({c})",
                "MICROSECOND({c})",
                "TIME_TO_SEC({c})",
                "SEC_TO_TIME(TIME_TO_SEC({c}))",
                "ADDTIME({c}, '00:01:00')",
                "SUBTIME({c}, '00:01:00')",
                "TIME_FORMAT({c}, '%H:%i:%s')",
            ]

        else:
            templates = [
                "{c}",
                "DATE({c})",
                "TIME({c})",
                "CAST(YEAR({c}) AS SIGNED)",
                "MONTH({c})",
                "DAY({c})",
                "DATE_ADD({c}, INTERVAL 1 DAY)",
                "DATE_SUB({c}, INTERVAL 1 DAY)",
            ]

        return random.choice(_format_templates(templates, name))

    if kind == "bool":
        templates = [
            "{c}",
            "NOT {c}",
            "IFNULL({c}, FALSE)",
            "COALESCE({c}, FALSE)",
            "CASE WHEN {c} THEN 1 ELSE 0 END",
        ]
        return random.choice(_format_templates(templates, name))

    return name


def gen_where_clause_for_derived(columns: List[ColumnMeta]) -> str:
    if not columns:
        return "1"

    cols = pick_columns(columns, min_n=1, max_n=min(3, len(columns)))
    if not cols:
        return "1"

    predicates = []
    for c in cols:
        name = quote_ident(c["name"])
        kind = c["kind"]

        if kind == "integer":
            candidates = [
                f"{name} IS NULL",
                f"{name} IS NOT NULL",
                f"{name} = 0",
                f"{name} <> 0",
                f"{name} > 0",
                f"{name} < 100",
                f"{name} BETWEEN -10 AND 10",
                f"ABS({name}) < 1000",
                f"MOD({name}, 2) = 0",
            ]
        elif kind == "floating":
            candidates = [
                f"{name} IS NULL",
                f"{name} IS NOT NULL",
                f"{name} = 0",
                f"{name} <> 0",
                f"{name} > 0",
                f"{name} < 100",
                f"ABS({name}) < 1000",
                f"ROUND({name}, 2) = 0",
            ]
        elif kind == "string":
            if is_enum_or_set_col(c):
                candidates = enum_set_predicates(name, c)
            else:
                candidates = [
                    f"{name} IS NULL",
                    f"{name} IS NOT NULL",
                    f"{name} = ''",
                    f"{name} <> 'clean_dir'",
                    f"{name} LIKE '%a%'",
                    f"{name} NOT LIKE '%a%'",
                    f"LENGTH({name}) > 0",
                    f"LOCATE('a', {name}) > 0",
                ]
        elif kind == "temporal":
            col_type = str(c.get("col_type", "")).upper().strip()

            if col_type == "YEAR":
                candidates = [
                    f"{name} IS NULL",
                    f"{name} IS NOT NULL",
                    f"{name} BETWEEN 1970 AND 2025",
                    f"{name} < 2030",
                    f"{name} > 1970",
                ]
            elif col_type == "TIME":
                candidates = [
                    f"{name} IS NULL",
                    f"{name} IS NOT NULL",
                    f"{name} < '23:59:59'",
                    f"{name} > '00:00:00'",
                    f"HOUR({name}) BETWEEN 0 AND 23",
                    f"MINUTE({name}) BETWEEN 0 AND 59",
                    f"SECOND({name}) BETWEEN 0 AND 59",
                ]
            else:
                candidates = [
                    f"{name} IS NULL",
                    f"{name} IS NOT NULL",
                    f"{name} < '2030-01-01'",
                    f"{name} > '1970-01-01'",
                    f"{name} BETWEEN '2000-01-01' AND '2025-12-31'",
                ]
        elif kind == "bool":
            candidates = [
                f"{name} IS NULL",
                f"{name} IS NOT NULL",
                f"{name} = TRUE",
                f"{name} = FALSE",
                f"IFNULL({name}, FALSE) IN (TRUE, FALSE)",
            ]
        else:
            candidates = [f"{name} IS NULL", f"{name} IS NOT NULL"]

        predicates.append(random.choice(candidates))

    if len(predicates) == 1:
        return predicates[0]
    return " AND ".join(f"({p})" for p in predicates)


def gen_select_basic(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sql = f"SELECT {', '.join(gen_expr(c, columns) for c in cols)} FROM {quote_ident(table_name)}"
    return make_query(sql, "basic_select", ["projection"], [c["name"] for c in cols])


def gen_select_where(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sql = (
        f"SELECT {', '.join(gen_expr(c, columns) for c in cols)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)}"
    )
    return make_query(sql, "where_select", ["projection", "where"], [c["name"] for c in cols])


def gen_select_order_limit(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    expr_infos = build_expr_alias_infos(select_cols, columns, "ol")

    primary_infos = random.sample(expr_infos, random.randint(1, min(3, len(expr_infos))))
    primary_order_parts = [
        (info["alias"], info["kind"], random.choice(["ASC", "DESC"]))
        for info in primary_infos
    ]
    tie_order_parts = [(info["alias"], info["kind"]) for info in expr_infos]
    order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)

    inner_select = ", ".join(
        f"{info['expr']} AS {quote_ident(info['alias'])}"
        for info in expr_infos
    )
    outer_select = ", ".join(quote_ident(info["alias"]) for info in expr_infos)

    limit_clause, limit_features = gen_limit_clause()

    sql = (
        f"SELECT {outer_select} "
        f"FROM ("
        f"SELECT {inner_select} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)}"
        f") AS {quote_ident('ord_src')} "
        f"ORDER BY {', '.join(order_parts)} "
        f"{limit_clause}"
    )

    return make_query(
        sql,
        "order_limit_select",
        ["projection", "where", "order_by", "stable_order", *limit_features],
        [c["name"] for c in select_cols],
    )

def gen_select_distinct(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    expr_infos = build_expr_alias_infos(select_cols, columns, "ds")

    inner_select = ", ".join(
        f"{info['expr']} AS {quote_ident(info['alias'])}"
        for info in expr_infos
    )
    outer_select = ", ".join(quote_ident(info["alias"]) for info in expr_infos)

    sql = f"SELECT DISTINCT {inner_select} FROM {quote_ident(table_name)}"
    features = ["projection", "distinct"]

    if random.random() < 0.5:
        sql += f" WHERE {gen_where_clause(columns)}"
        features.append("where")

    if random.random() < 0.5:
        primary_infos = random.sample(expr_infos, random.randint(1, min(2, len(expr_infos))))
        primary_order_parts = [
            (info["alias"], info["kind"], random.choice(["ASC", "DESC"]))
            for info in primary_infos
        ]
        tie_order_parts = [(info["alias"], info["kind"]) for info in expr_infos]
        order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)

        limit_clause, limit_features = gen_limit_clause()
        sql = (
            f"SELECT {outer_select} "
            f"FROM ({sql}) AS {quote_ident('dist_src')} "
            f"ORDER BY {', '.join(order_parts)} "
            f"{limit_clause}"
        )
        features.extend(["order_by", "stable_order", *limit_features])

    return make_query(sql, "distinct_select", features, [c["name"] for c in select_cols])


def gen_select_union_all(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))
    exprs = [gen_expr(c, columns) for c in select_cols]

    q1 = f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
    q2 = f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"

    sql = f"{q1} UNION ALL {q2}"
    return make_query(sql, "union_all_select", ["projection", "where", "union_all"], [c["name"] for c in select_cols])

def gen_select_union(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))
    exprs = [gen_expr(c, columns) for c in select_cols]

    q1 = f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
    q2 = f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"

    sql = f"{q1} UNION {q2}"
    return make_query(
        sql,
        "union_select",
        ["projection", "where", "union"],
        [c["name"] for c in select_cols],
    )

def gen_select_left_join(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_where(table_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]


    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(table_name)} AS {quote_ident('a')} "
        f"LEFT JOIN {quote_ident(table_name)} AS {quote_ident('b')} "
        f"ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "

    )
    return make_query(
        sql,
        "left_join_select",
        ["projection", "left_join", "where"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )

def gen_select_scalar_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    if not numeric_like:
        return gen_select_where(table_name, columns)

    join_col = random.choice(numeric_like)
    value_col = random.choice(numeric_like)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]

    scalar_sql = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)})"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(table_name)} AS {quote_ident('o')} "
        f"WHERE {qualified_name('o', value_col['name'])} <=> {scalar_sql}"
    )
    return make_query(
        sql,
        "scalar_subquery_select",
        ["projection", "where", "subquery", "scalar_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"], value_col["name"]],
    )

def gen_select_derived_table(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    inner_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    inner_items: List[str] = []
    derived_cols: List[ColumnMeta] = []

    for idx, col in enumerate(inner_cols):
        expr = gen_expr(col, columns)
        alias = f"d_{idx}"
        kind = infer_expr_kind(col, expr)
        inner_items.append(f"{expr} AS {quote_ident(alias)}")
        derived_cols.append({
            "name": alias,
            "col_type": infer_expr_col_type(col, expr, kind),
            "kind": kind,
            "samples": [],
        })

    inner_sql = (
        f"(SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')}"
    )

    safe_derived_cols = get_safe_derived_cols(derived_cols)

    if not safe_derived_cols:
        outer_cols = random.sample(derived_cols, random.randint(1, min(4, len(derived_cols))))
        outer_exprs = [quote_ident(c["name"]) for c in outer_cols]
    else:
        outer_cols = random.sample(safe_derived_cols, random.randint(1, min(4, len(safe_derived_cols))))
        outer_exprs = [gen_expr_for_derived(c, safe_derived_cols) for c in outer_cols]

    sql = f"SELECT {', '.join(outer_exprs)} FROM {inner_sql}"
    features = ["projection", "derived_table", "where"]  

    if random.random() < 0.5 and safe_derived_cols:
        sql += f" WHERE {gen_where_clause_for_derived(safe_derived_cols)}"
        features.append("outer_filter")

    if random.random() < 0.5 and safe_derived_cols:
        primary_order_parts = [
            f"{gen_expr_for_derived(c, safe_derived_cols)} {random.choice(['ASC', 'DESC'])}"
            for c in random.sample(safe_derived_cols, random.randint(1, min(2, len(safe_derived_cols))))
        ]
        order_parts = build_stable_order_parts(primary_order_parts, outer_exprs, default_direction="ASC")
        limit_clause, limit_features = gen_limit_clause()
        sql += f" ORDER BY {', '.join(order_parts)} {limit_clause}"
        features.extend(["order_by", "stable_order", *limit_features])

    return make_query(
        sql,
        "derived_table_select",
        features,
        [c["name"] for c in inner_cols],
    )

def gen_select_group_by(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
    agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    # agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal")]

    if not group_candidates:
        return gen_select_basic(table_name, columns)

    key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
    used_cols = [col["name"] for col, _ in key_pairs]
    select_key_exprs = [f"{expr} AS {quote_ident(f'gk{i}') }" for i, (_, expr) in enumerate(key_pairs)]
    group_aliases = ", ".join(quote_ident(f"gk{i}") for i in range(len(key_pairs)))

    agg_exprs = ["COUNT(*)"]
    agg_col = None
    if agg_candidates:
        used_names = set(used_cols)
        usable_agg = [c for c in agg_candidates if c["name"] not in used_names] or agg_candidates
        agg_col = random.choice(usable_agg)
        used_cols.append(agg_col["name"])
        agg_exprs = gen_agg_exprs(agg_col)

    chosen_aggs = random.sample(agg_exprs, random.randint(1, min(4, len(agg_exprs))))
    sql = (
        f"SELECT {', '.join(select_key_exprs + chosen_aggs)} "
        f"FROM {quote_ident(table_name)} GROUP BY {group_aliases}"
    )
    features = ["group_by", "aggregate", "group_expr", "multi_group_key" if len(key_pairs) > 1 else "single_group_key"]

    if random.random() < 0.5:
        sql += f" HAVING {gen_composite_having_clause(agg_col)}"
        features.append("having")

    return make_query(sql, "group_by_select", features, used_cols)


def gen_select_type_specific(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    candidates = [c for c in columns if c["kind"] != "unknown"]
    if not candidates:
        return gen_select_basic(table_name, columns)

    col = random.choice(candidates)
    sql = (
        f"SELECT {gen_expr(col, columns)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_predicate(col, columns)}"
    )
    return make_query(sql, "type_specific_select", ["projection", "where", "type_specific", col["kind"]], [col["name"]])

def gen_select_in_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    filter_candidates = [c for c in columns if c["kind"] in ("integer", "temporal", "bool")]
    # filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
    if not filter_candidates:
        return gen_select_where(table_name, columns)

    sub_col = random.choice(filter_candidates)
    sub_name = quote_ident(sub_col["name"])
    select_exprs = [gen_expr(c, columns) for c in select_cols]
    sub_pred_col = random.choice(filter_candidates)
    subquery = f"SELECT {sub_name} FROM {quote_ident(table_name)} WHERE {gen_predicate(sub_pred_col, columns)}"
    sql = (
        f"SELECT {', '.join(select_exprs)} FROM {quote_ident(table_name)} "
        f"WHERE {sub_name} IN ({subquery})"
    )
    return make_query(
        sql,
        "in_subquery_select",
        ["projection", "where", "subquery", "in_subquery"],
        [c["name"] for c in select_cols] + [sub_col["name"]],
    )

def gen_select_not_in_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    filter_candidates = [c for c in columns if c["kind"] in ("integer", "temporal", "bool")]
    # filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
    if not filter_candidates:
        return gen_select_where(table_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sub_col = random.choice(filter_candidates)
    sub_pred_col = random.choice(filter_candidates)

    select_exprs = [gen_expr(c, columns) for c in select_cols]
    subquery = f"SELECT {quote_ident(sub_col['name'])} FROM {quote_ident(table_name)} WHERE {gen_predicate(sub_pred_col, columns)}"

    sql = (
        f"SELECT {', '.join(select_exprs)} FROM {quote_ident(table_name)} "
        f"WHERE {quote_ident(sub_col['name'])} NOT IN ({subquery})"
    )
    return make_query(
        sql,
        "not_in_subquery_select",
        ["projection", "where", "subquery", "not_in_subquery"],
        [c["name"] for c in select_cols] + [sub_col["name"]],
    )

def gen_select_exists_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_where(table_name, columns)

    join_col = random.choice(join_candidates)
    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    exists_sql = (
        f"SELECT 1 FROM {quote_ident(table_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)} AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
    )
    sql = (
        f"SELECT {', '.join(select_exprs)} FROM {quote_ident(table_name)} AS {quote_ident('o')} "
        f"WHERE EXISTS ({exists_sql})"
    )
    return make_query(
        sql,
        "exists_subquery_select",
        ["projection", "where", "subquery", "exists_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )

def gen_select_not_exists_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_where(table_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    join_col = random.choice(join_candidates)

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    exists_sql = (
        f"SELECT 1 FROM {quote_ident(table_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)} AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} FROM {quote_ident(table_name)} AS {quote_ident('o')} "
        f"WHERE NOT EXISTS ({exists_sql})"
    )
    return make_query(
        sql,
        "not_exists_subquery_select",
        ["projection", "where", "subquery", "not_exists_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_select_self_join(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_where(table_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]


    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(table_name)} AS {quote_ident('a')} "
        f"JOIN {quote_ident(table_name)} AS {quote_ident('b')} ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "
    )
    return make_query(
        sql,
        "self_join_select",
        ["projection", "join", "where"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )

def gen_select_right_join(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_where(table_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(table_name)} AS {quote_ident('a')} "
        f"RIGHT JOIN {quote_ident(table_name)} AS {quote_ident('b')} "
        f"ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')} "
    )
    return make_query(
        sql,
        "right_join_select",
        ["projection", "right_join", "where"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )

def gen_select_project_scalar_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    if not numeric_like:
        return gen_select_where(table_name, columns)

    join_col = random.choice(numeric_like)
    value_col = random.choice(numeric_like)
    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    scalar_expr = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)})"
    )

    sql = (
        f"SELECT {', '.join(select_exprs + [scalar_expr])} "
        f"FROM {quote_ident(table_name)} AS {quote_ident('o')} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'o')}"
    )
    return make_query(
        sql,
        "project_scalar_subquery_select",
        ["projection", "where", "subquery", "project_scalar_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"], value_col["name"]],
    )

def gen_select_union_group_by(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
    agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

    if not group_candidates:
        return gen_select_union(table_name, columns)

    key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
    used_cols = [col["name"] for col, _ in key_pairs]

    agg_col = None
    chosen_aggs = ["COUNT(*)"]
    if agg_candidates:
        usable_agg = [c for c in agg_candidates if c["name"] not in set(used_cols)] or agg_candidates
        agg_col = random.choice(usable_agg)
        used_cols.append(agg_col["name"])
        agg_pool = gen_agg_exprs(agg_col)
        chosen_aggs = random.sample(agg_pool, random.randint(1, min(2, len(agg_pool))))

    select_key_exprs = [f"{expr} AS {quote_ident(f'gk{i}')}" for i, (_, expr) in enumerate(key_pairs)]
    group_aliases = ", ".join(quote_ident(f"gk{i}") for i in range(len(key_pairs)))
    select_list = ", ".join(select_key_exprs + chosen_aggs)

    features = ["projection", "where", "union", "group_by", "aggregate"]

    left_sql = (
        f"SELECT {select_list} FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"GROUP BY {group_aliases}"
    )
    left_has_having = random.random() < 0.6
    if left_has_having:
        left_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

    right_sql = (
        f"SELECT {select_list} FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"GROUP BY {group_aliases}"
    )
    right_has_having = random.random() < 0.6
    if right_has_having:
        right_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

    if left_has_having or right_has_having:
        features.append("having")

    sql = f"{left_sql} UNION {right_sql}"
    return make_query(
        sql,
        "union_group_by_select",
        features,
        used_cols,
    )


def gen_select_derived_join(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_select_self_join(table_name, columns)

    join_col = random.choice(join_candidates)

    inner_items: List[str] = [f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"]
    derived_cols: List[ColumnMeta] = [{
        "name": "d_join",
        "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
        "kind": join_col["kind"],
        "samples": [],
    }]

    other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
    if other_inner_cols:
        chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
        for idx, col in enumerate(chosen_inner):
            expr = gen_expr(col, columns)
            alias = f"d_{idx}"
            inner_items.append(f"{expr} AS {quote_ident(alias)}")
            derived_cols.append({
                "name": alias,
                "col_type": str(col.get("col_type", "")) or col["kind"],
                "kind": infer_expr_kind(col, expr),
                "samples": [],
            })

    d_join_ref = qualified_name("d", "d_join")
    b_join_ref = qualified_name("b", join_col["name"])
    join_cond = build_join_condition_by_refs(d_join_ref, b_join_ref, join_col["kind"])

    outer_items: List[str] = []
    chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
    for col in chosen_d_cols:
        outer_items.append(qualified_name("d", col["name"]))

    chosen_b_cols = random.sample(columns, random.randint(1, min(2, len(columns))))
    for col in chosen_b_cols:
        outer_items.append(gen_expr_on_ref(col, "b"))

    sql = (
        f"SELECT {', '.join(outer_items)} "
        f"FROM (SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')} "
        f"JOIN {quote_ident(table_name)} AS {quote_ident('b')} "
        f"ON {join_cond} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')}"
    )

    return make_query(
        sql,
        "derived_join_select",
        ["projection", "derived_table", "join", "where"],
        [c["name"] for c in columns],
    )


def gen_select_derived_scalar_subquery(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    value_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

    if not join_candidates or not value_candidates:
        return gen_select_scalar_subquery(table_name, columns)

    join_col = random.choice(join_candidates)
    value_col = random.choice(value_candidates)

    inner_items: List[str] = [f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"]
    derived_cols: List[ColumnMeta] = [{
        "name": "d_join",
        "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
        "kind": join_col["kind"],
        "samples": [],
    }]

    other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
    if other_inner_cols:
        chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
        for idx, col in enumerate(chosen_inner):
            expr = gen_expr(col, columns)
            alias = f"d_{idx}"
            inner_items.append(f"{expr} AS {quote_ident(alias)}")
            derived_cols.append({
                "name": alias,
                "col_type": str(col.get("col_type", "")) or col["kind"],
                "kind": infer_expr_kind(col, expr),
                "samples": [],
            })

    outer_items: List[str] = []
    chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
    for col in chosen_d_cols:
        outer_items.append(qualified_name("d", col["name"]))

    d_join_ref = qualified_name("d", "d_join")
    i_join_ref = qualified_name("i", join_col["name"])
    corr_cond = build_join_condition_by_refs(d_join_ref, i_join_ref, join_col["kind"])

    scalar_sql = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
        f"WHERE {corr_cond})"
    )
    outer_items.append(scalar_sql)

    sql = (
        f"SELECT {', '.join(outer_items)} "
        f"FROM (SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')} "
        f"WHERE {qualified_name('d', 'd_join')} IS NOT NULL"
    )

    return make_query(
        sql,
        "derived_scalar_subquery_select",
        ["projection", "derived_table", "where", "scalar_subquery"],
        [c["name"] for c in columns],
    )

def gen_select_window(
    table_name: str,
    columns: List[ColumnMeta],
    alias_prefix: str = "wf",
) -> QueryInfo:
    order_parts = build_deterministic_order_parts(columns)
    if not order_parts:
        return gen_select_where(table_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))
    raw_select_exprs = [gen_expr(c, columns) for c in select_cols]
    select_exprs = [
        f"{expr} AS {quote_ident(f'{alias_prefix}_{i}')}"
        for i, expr in enumerate(raw_select_exprs)
    ]

    partition_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    partition_clause = ""
    if partition_candidates and random.random() < 0.6:
        pcols = random.sample(partition_candidates, random.randint(1, min(2, len(partition_candidates))))
        partition_clause = "PARTITION BY " + ", ".join(gen_group_key_expr(c) for c in pcols) + " "

    window_spec = f"OVER ({partition_clause}ORDER BY {', '.join(order_parts)})"
    window_exprs = [
        f"ROW_NUMBER() {window_spec}",
        f"RANK() {window_spec}",
        f"DENSE_RANK() {window_spec}",
        f"COUNT(*) {window_spec}",
    ]

    numeric_cols = [c for c in columns if c["kind"] in ("integer", "floating")]
    if numeric_cols:
        n = quote_ident(random.choice(numeric_cols)["name"])
        window_exprs.extend([
            f"SUM(CAST({n} AS DOUBLE)) {window_spec}",
            f"AVG(CAST({n} AS DOUBLE)) {window_spec}",
            f"LAG({n}, 1) {window_spec}",
            f"LEAD({n}, 1) {window_spec}",
        ])

    chosen_windows = random.sample(window_exprs, random.randint(1, min(3, len(window_exprs))))
    window_items = []
    window_aliases = []

    for i, expr in enumerate(chosen_windows):
        alias = f"{alias_prefix}_{len(select_exprs) + i}"
        window_items.append(f"{expr} AS {quote_ident(alias)}")
        window_aliases.append(alias)

    final_order_parts = _dedupe_keep_order(
        order_parts + [f"{quote_ident(alias)} ASC" for alias in window_aliases]
    )

    sql = (
        f"SELECT {', '.join(select_exprs + window_items)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"ORDER BY {', '.join(final_order_parts)} "
        f"LIMIT 20"
    )
    return make_query(
        sql,
        "window_select",
        ["projection", "where", "window_function", "order_by", "stable_order", "limit"],
        [c["name"] for c in select_cols],
    )

def infer_agg_expr_col_type(agg_col: Optional[ColumnMeta], agg_expr: str, kind: str) -> str:
    if agg_col is None:
        return kind

    expr = agg_expr.upper().strip()
    src_type = str(agg_col.get("col_type", "")).upper().strip()

    if expr.startswith(("MIN(", "MAX(")):
        if "AS DATETIME" in expr:
            return "DATETIME"
        if src_type in ("YEAR", "TIME", "DATE", "DATETIME", "TIMESTAMP"):
            return src_type

    return kind

def gen_select_agg_outer(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
    agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    if not group_candidates:
        return gen_select_group_by(table_name, columns)

    key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
    inner_items = []
    derived_cols = []
    group_aliases = []
    used_cols = []

    idx = 0
    for col, expr in key_pairs:
        alias = f"d_{idx}"
        inner_items.append(f"{expr} AS {quote_ident(alias)}")
        group_aliases.append(quote_ident(alias))
        kind = infer_expr_kind(col, expr)
        derived_cols.append({
            "name": alias,
            "col_type": infer_expr_col_type(col, expr, kind),
            "kind": kind,
            "samples": [],
        })
        used_cols.append(col["name"])
        idx += 1

    agg_col = random.choice(agg_candidates) if agg_candidates else None
    agg_exprs = ["COUNT(*)"] if agg_col is None else gen_agg_exprs(agg_col)
    for agg_expr in random.sample(agg_exprs, random.randint(1, min(3, len(agg_exprs)))):
        alias = f"d_{idx}"
        inner_items.append(f"{agg_expr} AS {quote_ident(alias)}")
        kind = infer_agg_expr_kind(agg_col, agg_expr)
        derived_cols.append({
            "name": alias,
            "col_type": infer_agg_expr_col_type(agg_col, agg_expr, kind),
            "kind": kind,
            "samples": [],
        })
        if agg_col:
            used_cols.append(agg_col["name"])
        idx += 1

    safe_cols = get_safe_derived_cols(derived_cols)
    if not safe_cols:
        return gen_select_group_by(table_name, columns)

    outer_cols = random.sample(safe_cols, random.randint(1, min(4, len(safe_cols))))
    raw_outer_exprs = [gen_expr_for_derived(c, safe_cols) for c in outer_cols]
    outer_exprs = [
        f"{expr} AS {quote_ident(f'ao_{i}')}"
        for i, expr in enumerate(raw_outer_exprs)
    ]
    inner_sql = (
        f"SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(table_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"GROUP BY {', '.join(group_aliases)}"
    )

    sql = f"SELECT {', '.join(outer_exprs)} FROM ({inner_sql}) AS {quote_ident('d')}"

    features = ["projection", "aggregate", "group_by", "derived_table", "where", "order_by", "stable_order", "limit"]

    if random.random() < 0.5:
        sql += f" WHERE {gen_where_clause_for_derived(safe_cols)}"
        features.append("outer_filter")

    order_parts = [f"{quote_ident(f'ao_{i}')} ASC" for i in range(len(raw_outer_exprs))]
    sql += f" ORDER BY {', '.join(order_parts)} LIMIT 20"

    return make_query(
        sql,
        "agg_outer_select",
        features,
        list(dict.fromkeys(used_cols)),
    )


def generate_source_query_for_view(table_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    category = random.choice([
        "basic_select",
        "where_select",
        "order_limit_select",
        "group_by_select",
        "type_specific_select",
        "distinct_select",
        "union_all_select",
        "union_select",
        "union_group_by_select",
        "in_subquery_select",
        "not_in_subquery_select",
        "exists_subquery_select",
        "not_exists_subquery_select",
        "scalar_subquery_select",
        "project_scalar_subquery_select",
        "join_select",
        "left_join_select",
        "right_join_select",
        "derived_table_select",
        "derived_join_select",
        "derived_scalar_subquery_select",
        "window_select",
        "agg_outer_select",
        "expr_agg_group_by_select",
    ])

    def _make_source_query(
        sql: str,
        features: List[str],
        columns_used: List[str],
        output_columns: List[ColumnMeta],
        actual_type: str,
    ) -> QueryInfo:
        return make_query(
            sql=sql,
            category="source_query_for_view",
            features=features,
            columns_used=columns_used,
            output_columns=output_columns,
            requested_type=category,
            actual_type=actual_type,
        )

    selected_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    output_columns: List[ColumnMeta] = []

    if category == "expr_agg_group_by_select":
        return gen_source_expr_agg_group_by(table_name, columns)

    def _aliased_projection(ref: Optional[str] = None) -> Tuple[List[str], List[ColumnMeta]]:
        exprs: List[str] = []
        outs: List[ColumnMeta] = []
        for idx, col in enumerate(selected_cols):
            expr = gen_expr_on_ref(col, ref) if ref else gen_expr(col, columns)
            alias = f"vc_{idx}"
            exprs.append(f"{expr} AS {quote_ident(alias)}")
            kind = infer_expr_kind(col, expr)
            outs.append({
                "name": alias,
                "col_type": infer_expr_col_type(col, expr, kind),
                "kind": kind,
                "samples": [],
            })
        return exprs, outs

    def _build_group_by_source() -> QueryInfo:
        group_candidates = [c for c in columns if
                            c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
        agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

        if not group_candidates:
            exprs, outs = _aliased_projection()
            sql = f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)}"
            return _make_source_query(
                sql=sql,
                features=["view_source", "basic_select", "projection", "fallback"],
                columns_used=[c["name"] for c in selected_cols],
                output_columns=outs,
                actual_type="basic_select",
            )

        key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
        group_aliases = []
        expr_items: List[str] = []
        outs: List[ColumnMeta] = []
        used_cols: List[str] = []
        idx = 0
        for col, expr in key_pairs:
            alias = f"vc_{idx}"
            expr_items.append(f"{expr} AS {quote_ident(alias)}")
            group_aliases.append(quote_ident(alias))
            outs.append({
                "name": alias,
                "col_type": str(col.get("col_type", "")) or col["kind"],
                "kind": infer_expr_kind(col, expr),
                "samples": [],
            })
            used_cols.append(col["name"])
            idx += 1

        agg_col = None
        agg_exprs = ["COUNT(*)"]
        if agg_candidates:
            usable_agg = [c for c in agg_candidates if c["name"] not in set(used_cols)] or agg_candidates
            agg_col = random.choice(usable_agg)
            agg_exprs = gen_agg_exprs(agg_col)
            used_cols.append(agg_col["name"])

        chosen_aggs = random.sample(agg_exprs, random.randint(1, min(3, len(agg_exprs))))
        for agg_expr in chosen_aggs:
            alias = f"vc_{idx}"
            agg_kind = infer_agg_expr_kind(agg_col, agg_expr)
            expr_items.append(f"{agg_expr} AS {quote_ident(alias)}")
            outs.append({
                "name": alias,
                "col_type": infer_agg_expr_col_type(agg_col, agg_expr, agg_kind),
                "kind": agg_kind,
                "samples": [],
            })
            idx += 1

        features = ["view_source", "group_by_select", "projection", "aggregate", "group_expr"]

        sql = f"SELECT {', '.join(expr_items)} FROM {quote_ident(table_name)} GROUP BY {', '.join(group_aliases)}"
        if random.random() < 0.5:
            sql += f" HAVING {gen_composite_having_clause(agg_col)}"
            features.append("having")

        return _make_source_query(
            sql=sql,
            features=features,
            columns_used=used_cols,
            output_columns=outs,
            actual_type="group_by_select",
        )

    if category == "group_by_select":
        return _build_group_by_source()

    if category == "type_specific_select":
        candidates = [c for c in columns if c["kind"] != "unknown"]
        if candidates:
            col = random.choice(candidates)
            expr = gen_expr(col, columns)
            expr_kind = infer_expr_kind(col, expr)

            output_columns = [{
                "name": "vc_0",
                "col_type": infer_expr_col_type(col, expr, expr_kind),
                "kind": expr_kind,
                "samples": [],
            }]

            sql = (
                f"SELECT {expr} AS {quote_ident('vc_0')} "
                f"FROM {quote_ident(table_name)} "
                f"WHERE {gen_predicate(col, columns)}"
            )

            return _make_source_query(
                sql=sql,
                features=["view_source", "type_specific_select", "projection", "where", col["kind"]],
                columns_used=[col["name"]],
                output_columns=output_columns,
                actual_type="type_specific_select",
            )

    if category == "union_group_by_select":
        group_candidates = [c for c in columns if
                            c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
        agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

        if group_candidates:
            key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
            used_cols = [col["name"] for col, _ in key_pairs]

            agg_col = None
            chosen_aggs = ["COUNT(*)"]
            if agg_candidates:
                usable_agg = [c for c in agg_candidates if c["name"] not in set(used_cols)] or agg_candidates
                agg_col = random.choice(usable_agg)
                used_cols.append(agg_col["name"])
                agg_pool = gen_agg_exprs(agg_col)
                chosen_aggs = random.sample(agg_pool, random.randint(1, min(2, len(agg_pool))))

            expr_items: List[str] = []
            output_columns: List[ColumnMeta] = []
            group_aliases: List[str] = []
            idx = 0

            for col, expr in key_pairs:
                alias = f"vc_{idx}"
                expr_items.append(f"{expr} AS {quote_ident(alias)}")
                group_aliases.append(quote_ident(alias))
                output_columns.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": infer_expr_kind(col, expr),
                    "samples": [],
                })
                idx += 1

            for agg_expr in chosen_aggs:
                alias = f"vc_{idx}"
                agg_kind = infer_agg_expr_kind(agg_col, agg_expr)
                expr_items.append(f"{agg_expr} AS {quote_ident(alias)}")
                output_columns.append({
                    "name": alias,
                    "col_type": infer_agg_expr_col_type(agg_col, agg_expr, agg_kind),
                    "kind": agg_kind,
                    "samples": [],
                })
                idx += 1

            select_list = ", ".join(expr_items)
            group_list = ", ".join(group_aliases)

            features = ["view_source", "union_group_by_select", "projection", "where", "union", "group_by", "aggregate"]

            left_sql = (
                f"SELECT {select_list} "
                f"FROM {quote_ident(table_name)} "
                f"WHERE {gen_where_clause(columns)} "
                f"GROUP BY {group_list}"
            )
            left_has_having = random.random() < 0.6
            if left_has_having:
                left_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

            right_sql = (
                f"SELECT {select_list} "
                f"FROM {quote_ident(table_name)} "
                f"WHERE {gen_where_clause(columns)} "
                f"GROUP BY {group_list}"
            )
            right_has_having = random.random() < 0.6
            if right_has_having:
                right_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

            if left_has_having or right_has_having:
                features.append("having")

            sql = f"{left_sql} UNION {right_sql}"

            return _make_source_query(
                sql=sql,
                features=features,
                columns_used=used_cols,
                output_columns=output_columns,
                actual_type="union_group_by_select",
            )

    if category == "join_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)
            exprs: List[str] = []
            outs: List[ColumnMeta] = []
            for idx, col in enumerate(selected_cols):
                ref = random.choice(["a", "b"])
                expr = gen_expr_on_ref(col, ref)
                alias = f"vc_{idx}"
                exprs.append(f"{expr} AS {quote_ident(alias)}")
                outs.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": infer_expr_kind(col, expr),
                    "samples": [],
                })

            sql = (
                f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} AS {quote_ident('a')} "
                f"JOIN {quote_ident(table_name)} AS {quote_ident('b')} ON {build_join_condition('a', 'b', join_col)} "
                f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "join_select", "projection", "join", "where"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"]],
                output_columns=outs,
                actual_type="join_select",
            )

    if category == "left_join_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)
            exprs: List[str] = []
            outs: List[ColumnMeta] = []
            for idx, col in enumerate(selected_cols):
                ref = random.choice(["a", "b"])
                expr = gen_expr_on_ref(col, ref)
                alias = f"vc_{idx}"
                exprs.append(f"{expr} AS {quote_ident(alias)}")
                outs.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": infer_expr_kind(col, expr),
                    "samples": [],
                })

            sql = (
                f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} AS {quote_ident('a')} "
                f"LEFT JOIN {quote_ident(table_name)} AS {quote_ident('b')} ON {build_join_condition('a', 'b', join_col)} "
                f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "left_join_select", "projection", "left_join", "where"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"]],
                output_columns=outs,
                actual_type="left_join_select",
            )

    if category == "exists_subquery_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)
            aliased_exprs, output_columns = _aliased_projection(ref="o")
            exists_sql = (
                f"SELECT 1 FROM {quote_ident(table_name)} AS {quote_ident('i')} "
                f"WHERE {build_join_condition('o', 'i', join_col)} AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
            )
            sql = (
                f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)} AS {quote_ident('o')} "
                f"WHERE EXISTS ({exists_sql})"
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "exists_subquery_select", "projection", "where", "subquery", "exists_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"]],
                output_columns=output_columns,
                actual_type="exists_subquery_select",
            )

    if category == "scalar_subquery_select":
        numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
        if numeric_like:
            join_col = random.choice(numeric_like)
            value_col = random.choice(numeric_like)
            aliased_exprs, output_columns = _aliased_projection(ref="o")

            scalar_sql = (
                f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
                f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
                f"WHERE {build_join_condition('o', 'i', join_col)})"
            )

            sql = (
                f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)} AS {quote_ident('o')} "
                f"WHERE {qualified_name('o', value_col['name'])} <=> {scalar_sql}"
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "scalar_subquery_select", "projection", "where", "subquery", "scalar_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"], value_col["name"]],
                output_columns=output_columns,
                actual_type="scalar_subquery_select",
            )

    if category == "in_subquery_select":
        filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
        if filter_candidates:
            filter_col = random.choice(filter_candidates)
            aliased_exprs, output_columns = _aliased_projection()
            filter_name = quote_ident(filter_col["name"])
            sub_pred_col = random.choice(filter_candidates)
            subquery = f"SELECT {filter_name} FROM {quote_ident(table_name)} WHERE {gen_predicate(sub_pred_col, columns)}"
            sql = (
                f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)} "
                f"WHERE {filter_name} IN ({subquery})"
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "in_subquery_select", "projection", "where", "subquery", "in_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [filter_col["name"]],
                output_columns=output_columns,
                actual_type="in_subquery_select",
            )

    if category == "not_in_subquery_select":
        filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
        if filter_candidates:
            filter_col = random.choice(filter_candidates)
            aliased_exprs, output_columns = _aliased_projection()
            filter_name = quote_ident(filter_col["name"])
            sub_pred_col = random.choice(filter_candidates)
            subquery = (
                f"SELECT {filter_name} FROM {quote_ident(table_name)} "
                f"WHERE {gen_predicate(sub_pred_col, columns)}"
            )
            sql = (
                f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)} "
                f"WHERE {filter_name} NOT IN ({subquery})"
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "not_in_subquery_select", "projection", "where", "subquery", "not_in_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [filter_col["name"]],
                output_columns=output_columns,
                actual_type="not_in_subquery_select",
            )

    if category == "not_exists_subquery_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)
            aliased_exprs, output_columns = _aliased_projection(ref="o")
            exists_sql = (
                f"SELECT 1 FROM {quote_ident(table_name)} AS {quote_ident('i')} "
                f"WHERE {build_join_condition('o', 'i', join_col)} "
                f"AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
            )
            sql = (
                f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)} AS {quote_ident('o')} "
                f"WHERE NOT EXISTS ({exists_sql})"
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "not_exists_subquery_select", "projection", "where", "subquery", "not_exists_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"]],
                output_columns=output_columns,
                actual_type="not_exists_subquery_select",
            )

    if category == "project_scalar_subquery_select":
        numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
        if numeric_like:
            join_col = random.choice(numeric_like)
            value_col = random.choice(numeric_like)
            aliased_exprs, output_columns = _aliased_projection(ref="o")

            scalar_sql = (
                f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
                f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
                f"WHERE {build_join_condition('o', 'i', join_col)})"
            )

            alias = f"vc_{len(output_columns)}"
            scalar_item = f"{scalar_sql} AS {quote_ident(alias)}"

            sql = (
                f"SELECT {', '.join(aliased_exprs + [scalar_item])} "
                f"FROM {quote_ident(table_name)} AS {quote_ident('o')} "
                f"WHERE {gen_predicate_on_ref(random.choice(columns), 'o')}"
            )

            output_columns = output_columns + [{
                "name": f"vc_{len(output_columns)}",
                "col_type": str(value_col.get("col_type", "")) or value_col["kind"],
                "kind": value_col["kind"],
                "samples": [],
            }]

            return _make_source_query(
                sql=sql,
                features=["view_source", "project_scalar_subquery_select", "projection", "where", "subquery", "project_scalar_subquery"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"], value_col["name"]],
                output_columns=output_columns,
                actual_type="project_scalar_subquery_select",
            )

    if category == "derived_scalar_subquery_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        value_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

        if join_candidates and value_candidates:
            join_col = random.choice(join_candidates)
            value_col = random.choice(value_candidates)

            inner_items: List[str] = [
                f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"
            ]
            derived_cols: List[ColumnMeta] = [{
                "name": "d_join",
                "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
                "kind": join_col["kind"],
                "samples": [],
            }]

            other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
            if other_inner_cols:
                chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
                for idx, col in enumerate(chosen_inner):
                    expr = gen_expr(col, columns)
                    alias = f"d_{idx}"
                    inner_items.append(f"{expr} AS {quote_ident(alias)}")
                    derived_cols.append({
                        "name": alias,
                        "col_type": str(col.get("col_type", "")) or col["kind"],
                        "kind": infer_expr_kind(col, expr),
                        "samples": [],
                    })

            output_columns: List[ColumnMeta] = []
            outer_items: List[str] = []
            idx = 0

            chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
            for col in chosen_d_cols:
                expr = qualified_name("d", col["name"])
                alias = f"vc_{idx}"
                outer_items.append(f"{expr} AS {quote_ident(alias)}")
                output_columns.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": col["kind"],
                    "samples": [],
                })
                idx += 1

            d_join_ref = qualified_name("d", "d_join")
            i_join_ref = qualified_name("i", join_col["name"])
            corr_cond = build_join_condition_by_refs(d_join_ref, i_join_ref, join_col["kind"])

            scalar_sql = (
                f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
                f"FROM {quote_ident(table_name)} AS {quote_ident('i')} "
                f"WHERE {corr_cond})"
            )

            alias = f"vc_{idx}"
            outer_items.append(f"{scalar_sql} AS {quote_ident(alias)}")
            output_columns.append({
                "name": alias,
                "col_type": str(value_col.get("col_type", "")) or value_col["kind"],
                "kind": value_col["kind"],
                "samples": [],
            })

            sql = (
                f"SELECT {', '.join(outer_items)} "
                f"FROM (SELECT {', '.join(inner_items)} "
                f"FROM {quote_ident(table_name)} "
                f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')} "
                f"WHERE {qualified_name('d', 'd_join')} IS NOT NULL"
            )

            return _make_source_query(
                sql=sql,
                features=["view_source", "derived_scalar_subquery_select", "projection", "derived_table", "where", "scalar_subquery"],
                columns_used=[c["name"] for c in columns],
                output_columns=output_columns,
                actual_type="derived_scalar_subquery_select",
            )

    if category == "right_join_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)
            exprs: List[str] = []
            outs: List[ColumnMeta] = []
            for idx, col in enumerate(selected_cols):
                ref = random.choice(["a", "b"])
                expr = gen_expr_on_ref(col, ref)
                alias = f"vc_{idx}"
                exprs.append(f"{expr} AS {quote_ident(alias)}")
                outs.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": infer_expr_kind(col, expr),
                    "samples": [],
                })

            sql = (
                f"SELECT {', '.join(exprs)} FROM {quote_ident(table_name)} AS {quote_ident('a')} "
                f"RIGHT JOIN {quote_ident(table_name)} AS {quote_ident('b')} "
                f"ON {build_join_condition('a', 'b', join_col)} "
                f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')} "
            )
            return _make_source_query(
                sql=sql,
                features=["view_source", "right_join_select", "projection", "right_join", "where"],
                columns_used=[c["name"] for c in selected_cols] + [join_col["name"]],
                output_columns=outs,
                actual_type="right_join_select",
            )

    if category == "union_all_select":
        left_exprs, output_columns = _aliased_projection()
        right_exprs = left_exprs[:]
        left_sql = f"SELECT {', '.join(left_exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
        right_sql = f"SELECT {', '.join(right_exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
        sql = f"{left_sql} UNION ALL {right_sql}"
        return _make_source_query(
            sql=sql,
            features=["view_source", "union_all_select", "projection", "where", "union_all"],
            columns_used=[c["name"] for c in selected_cols],
            output_columns=output_columns,
            actual_type="union_all_select",
        )

    if category == "union_select":
        left_exprs, output_columns = _aliased_projection()
        right_exprs = left_exprs[:]
        left_sql = f"SELECT {', '.join(left_exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
        right_sql = f"SELECT {', '.join(right_exprs)} FROM {quote_ident(table_name)} WHERE {gen_where_clause(columns)}"
        sql = f"{left_sql} UNION {right_sql}"
        return _make_source_query(
            sql=sql,
            features=["view_source", "union_select", "projection", "where", "union"],
            columns_used=[c["name"] for c in selected_cols],
            output_columns=output_columns,
            actual_type="union_select",
        )

    if category == "derived_table_select":
        inner_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
        inner_items: List[str] = []
        derived_cols: List[ColumnMeta] = []

        for idx, col in enumerate(inner_cols):
            expr = gen_expr(col, columns)
            alias = f"d_{idx}"
            kind = infer_expr_kind(col, expr)
            inner_items.append(f"{expr} AS {quote_ident(alias)}")
            derived_cols.append({
                "name": alias,
                "col_type": infer_expr_col_type(col, expr, kind),
                "kind": kind,
                "samples": [],
            })

        safe_derived_cols = get_safe_derived_cols(derived_cols)

        if not safe_derived_cols:
            outer_pick = random.sample(derived_cols, random.randint(1, min(4, len(derived_cols))))
        else:
            outer_pick = random.sample(safe_derived_cols, random.randint(1, min(4, len(safe_derived_cols))))

        outer_items: List[str] = []
        outs: List[ColumnMeta] = []

        for idx, col in enumerate(outer_pick):
            if col["kind"] in DERIVED_SAFE_KINDS:
                expr = gen_expr_for_derived(col, safe_derived_cols if safe_derived_cols else outer_pick)
                kind = infer_expr_kind(col, expr)
            else:
                expr = quote_ident(col["name"])
                kind = col["kind"]

            alias = f"vc_{idx}"
            outer_items.append(f"{expr} AS {quote_ident(alias)}")
            outs.append({
                "name": alias,
                "col_type": kind,
                "kind": kind,
                "samples": [],
            })

        sql = (
            f"SELECT {', '.join(outer_items)} "
            f"FROM (SELECT {', '.join(inner_items)} "
            f"FROM {quote_ident(table_name)} "
            f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')}"
        )

        features = ["view_source", "derived_table_select", "projection", "derived_table", "where"]

        if random.random() < 0.5 and safe_derived_cols:
            sql += f" WHERE {gen_where_clause_for_derived(safe_derived_cols)}"
            features.append("outer_filter")

        return _make_source_query(
            sql=sql,
            features=features,
            columns_used=[c["name"] for c in inner_cols],
            output_columns=outs,
            actual_type="derived_table_select",
        )

    if category == "derived_join_select":
        join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
        if join_candidates:
            join_col = random.choice(join_candidates)

            inner_items: List[str] = [
                f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"
            ]
            derived_cols: List[ColumnMeta] = [{
                "name": "d_join",
                "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
                "kind": join_col["kind"],
                "samples": [],
            }]

            other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
            if other_inner_cols:
                chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
                for idx, col in enumerate(chosen_inner):
                    expr = gen_expr(col, columns)
                    alias = f"d_{idx}"
                    inner_items.append(f"{expr} AS {quote_ident(alias)}")
                    derived_cols.append({
                        "name": alias,
                        "col_type": str(col.get("col_type", "")) or col["kind"],
                        "kind": infer_expr_kind(col, expr),
                        "samples": [],
                    })

            d_join_ref = qualified_name("d", "d_join")
            b_join_ref = qualified_name("b", join_col["name"])
            join_cond = build_join_condition_by_refs(d_join_ref, b_join_ref, join_col["kind"])

            output_columns: List[ColumnMeta] = []
            outer_items: List[str] = []
            idx = 0

            chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
            for col in chosen_d_cols:
                expr = qualified_name("d", col["name"])
                alias = f"vc_{idx}"
                outer_items.append(f"{expr} AS {quote_ident(alias)}")
                output_columns.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": col["kind"],
                    "samples": [],
                })
                idx += 1

            chosen_b_cols = random.sample(columns, random.randint(1, min(2, len(columns))))
            for col in chosen_b_cols:
                expr = gen_expr_on_ref(col, "b")
                alias = f"vc_{idx}"
                outer_items.append(f"{expr} AS {quote_ident(alias)}")
                output_columns.append({
                    "name": alias,
                    "col_type": str(col.get("col_type", "")) or col["kind"],
                    "kind": infer_expr_kind(col, expr),
                    "samples": [],
                })
                idx += 1

            sql = (
                f"SELECT {', '.join(outer_items)} "
                f"FROM (SELECT {', '.join(inner_items)} "
                f"FROM {quote_ident(table_name)} "
                f"WHERE {gen_where_clause(columns)} ) AS {quote_ident('d')} "
                f"JOIN {quote_ident(table_name)} AS {quote_ident('b')} "
                f"ON {join_cond} "
                f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')}"
            )

            return _make_source_query(
                sql=sql,
                features=["view_source", "derived_join_select", "projection", "derived_table", "join", "where"],
                columns_used=[c["name"] for c in columns],
                output_columns=output_columns,
                actual_type="derived_join_select",
            )

    if category == "window_select":
        q = gen_select_window(table_name, columns)
        sql = f"SELECT * FROM ({q['sql']}) AS {quote_ident('src')}"
        return _make_source_query(
            sql=sql,
            features=dedup_features(["view_source", "window_select", "derived_table"] + q["features"]),
            columns_used=q["columns_used"],
            output_columns=[],
            actual_type="window_select",
        )

    if category == "agg_outer_select":
        group_candidates = [
            c for c in columns
            if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")
        ]

        if not group_candidates:
            aliased_exprs, output_columns = _aliased_projection()
            sql = f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)}"
            return _make_source_query(
                sql=sql,
                features=["view_source", "basic_select", "projection", "fallback"],
                columns_used=[c["name"] for c in selected_cols],
                output_columns=output_columns,
                actual_type="basic_select",
            )
        q = gen_select_agg_outer(table_name, columns)
        sql = f"SELECT * FROM ({q['sql']}) AS {quote_ident('src')}"
        return _make_source_query(
            sql=sql,
            features=dedup_features(["view_source", "agg_outer_select"] + q["features"]),
            columns_used=q["columns_used"],
            output_columns=[],
            actual_type="agg_outer_select",
        )

    aliased_exprs, output_columns = _aliased_projection()
    sql = f"SELECT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)}"
    actual_type = "basic_select"
    features = ["view_source", "basic_select", "projection", "fallback"]

    if category == "where_select":
        sql += f" WHERE {gen_where_clause(columns)}"
        actual_type = "where_select"
        features = ["view_source", "where_select", "projection", "where", "fallback"]

    elif category == "order_limit_select":
        sql += f" WHERE {gen_where_clause(columns)}"
        primary_outs = random.sample(output_columns, random.randint(1, min(3, len(output_columns))))
        primary_order_parts = [
            (col["name"], col["kind"], random.choice(["ASC", "DESC"]))
            for col in primary_outs
        ]
        tie_order_parts = [(col["name"], col["kind"]) for col in output_columns]
        order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)
        limit_clause, limit_features = gen_limit_clause()
        sql += f" ORDER BY {', '.join(order_parts)} {limit_clause}"
        actual_type = "order_limit_select"
        features = ["view_source", "order_limit_select", "projection", "where", "fallback", "order_by", "stable_order",
                    *limit_features]



    elif category == "distinct_select":
        sql = f"SELECT DISTINCT {', '.join(aliased_exprs)} FROM {quote_ident(table_name)}"
        actual_type = "distinct_select"
        features = ["view_source", "distinct_select", "projection", "distinct", "fallback"]
        if random.random() < 0.5:
            sql += f" WHERE {gen_where_clause(columns)}"
            features.append("where")
        if random.random() < 0.5:
            primary_outs = random.sample(output_columns, random.randint(1, min(2, len(output_columns))))
            primary_order_parts = [
                (col["name"], col["kind"], random.choice(["ASC", "DESC"]))
                for col in primary_outs
            ]
            tie_order_parts = [(col["name"], col["kind"]) for col in output_columns]
            order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)
            limit_clause, limit_features = gen_limit_clause()
            sql += f" ORDER BY {', '.join(order_parts)} {limit_clause}"
            features.extend(["order_by", "stable_order", *limit_features])
    return _make_source_query(
        sql=sql,
        features=features,
        columns_used=[c["name"] for c in selected_cols],
        output_columns=output_columns,
        actual_type=actual_type,
    )


def gen_view_select_basic(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sql = f"SELECT {', '.join(gen_expr(c, columns) for c in cols)} FROM {quote_ident(view_name)}"
    return make_query(sql, "view_basic_select", ["view_query", "projection"], [c["name"] for c in cols])


def gen_view_select_where(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sql = (
        f"SELECT {', '.join(gen_expr(c, columns) for c in cols)} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)}"
    )
    return make_query(sql, "view_where_select", ["view_query", "projection", "where"], [c["name"] for c in cols])


def gen_view_select_order_limit(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    expr_infos = build_expr_alias_infos(select_cols, columns, "vol")

    primary_infos = random.sample(expr_infos, random.randint(1, min(3, len(expr_infos))))
    primary_order_parts = [
        (info["alias"], info["kind"], random.choice(["ASC", "DESC"]))
        for info in primary_infos
    ]
    tie_order_parts = [(info["alias"], info["kind"]) for info in expr_infos]
    order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)

    inner_select = ", ".join(
        f"{info['expr']} AS {quote_ident(info['alias'])}"
        for info in expr_infos
    )
    outer_select = ", ".join(quote_ident(info["alias"]) for info in expr_infos)

    limit_clause, limit_features = gen_limit_clause()

    sql = (
        f"SELECT {outer_select} "
        f"FROM ("
        f"SELECT {inner_select} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)}"
        f") AS {quote_ident('v_ord_src')} "
        f"ORDER BY {', '.join(order_parts)} "
        f"{limit_clause}"
    )

    return make_query(
        sql,
        "view_order_limit_select",
        ["view_query", "projection", "where", "order_by", "stable_order", *limit_features],
        [c["name"] for c in select_cols],
    )


def gen_view_select_distinct(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    expr_infos = build_expr_alias_infos(select_cols, columns, "vds")

    inner_select = ", ".join(
        f"{info['expr']} AS {quote_ident(info['alias'])}"
        for info in expr_infos
    )
    outer_select = ", ".join(quote_ident(info["alias"]) for info in expr_infos)

    sql = f"SELECT DISTINCT {inner_select} FROM {quote_ident(view_name)}"
    features = ["view_query", "projection", "distinct"]

    if random.random() < 0.5:
        sql += f" WHERE {gen_where_clause(columns)}"
        features.append("where")

    if random.random() < 0.5:
        primary_infos = random.sample(expr_infos, random.randint(1, min(2, len(expr_infos))))
        primary_order_parts = [
            (info["alias"], info["kind"], random.choice(["ASC", "DESC"]))
            for info in primary_infos
        ]
        tie_order_parts = [(info["alias"], info["kind"]) for info in expr_infos]
        order_parts = build_stable_order_parts_from_aliases(primary_order_parts, tie_order_parts)

        limit_clause, limit_features = gen_limit_clause()
        sql = (
            f"SELECT {outer_select} "
            f"FROM ({sql}) AS {quote_ident('v_dist_src')} "
            f"ORDER BY {', '.join(order_parts)} "
            f"{limit_clause}"
        )
        features.extend(["order_by", "stable_order", *limit_features])

    return make_query(sql, "view_distinct_select", features, [c["name"] for c in select_cols])


def gen_view_select_union_all(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))
    exprs = [gen_expr(c, columns) for c in select_cols]

    q1 = f"SELECT {', '.join(exprs)} FROM {quote_ident(view_name)} WHERE {gen_where_clause(columns)}"
    q2 = f"SELECT {', '.join(exprs)} FROM {quote_ident(view_name)} WHERE {gen_where_clause(columns)}"

    sql = f"{q1} UNION ALL {q2}"
    return make_query(sql, "view_union_all_select", ["view_query", "projection", "where", "union_all"], [c["name"] for c in select_cols])


def gen_view_select_group_by(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
    agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    # agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal")]

    if not group_candidates:
        return gen_view_select_basic(view_name, columns)

    key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
    used_cols = [col["name"] for col, _ in key_pairs]
    select_key_exprs = [f"{expr} AS {quote_ident(f'gk{i}') }" for i, (_, expr) in enumerate(key_pairs)]
    group_aliases = ", ".join(quote_ident(f"gk{i}") for i in range(len(key_pairs)))

    agg_exprs = ["COUNT(*)"]
    agg_col = None
    if agg_candidates:
        usable_agg = [c for c in agg_candidates if c["name"] not in set(used_cols)] or agg_candidates
        agg_col = random.choice(usable_agg)
        used_cols.append(agg_col["name"])
        agg_exprs = gen_agg_exprs(agg_col)

    chosen_aggs = random.sample(agg_exprs, random.randint(1, min(4, len(agg_exprs))))
    sql = (
        f"SELECT {', '.join(select_key_exprs + chosen_aggs)} "
        f"FROM {quote_ident(view_name)} GROUP BY {group_aliases}"
    )
    features = ["view_query", "group_by", "aggregate", "group_expr", "multi_group_key" if len(key_pairs) > 1 else "single_group_key"]

    if random.random() < 0.5:
        sql += f" HAVING {gen_composite_having_clause(agg_col)}"
        features.append("having")

    return make_query(sql, "view_group_by_select", features, used_cols)

def gen_view_select_union(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    select_cols = random.sample(columns, random.randint(1, min(3, len(columns))))
    exprs = [gen_expr(c, columns) for c in select_cols]

    q1 = f"SELECT {', '.join(exprs)} FROM {quote_ident(view_name)} WHERE {gen_where_clause(columns)}"
    q2 = f"SELECT {', '.join(exprs)} FROM {quote_ident(view_name)} WHERE {gen_where_clause(columns)}"

    sql = f"{q1} UNION {q2}"
    return make_query(
        sql,
        "view_union_select",
        ["view_query", "projection", "where", "union"],
        [c["name"] for c in select_cols],
    )


def gen_view_select_in_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    filter_candidates = [c for c in columns if c["kind"] in ("integer", "temporal", "bool")]
    # filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
    if not filter_candidates:
        return gen_view_select_where(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sub_col = random.choice(filter_candidates)
    sub_pred_col = random.choice(filter_candidates)

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    subquery = (
        f"SELECT {qualified_name('i', sub_col['name'])} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {gen_predicate_on_ref(sub_pred_col, 'i')}"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE {qualified_name('o', sub_col['name'])} IN ({subquery})"
    )
    return make_query(
        sql,
        "view_in_subquery_select",
        ["view_query", "projection", "where", "subquery", "in_subquery"],
        [c["name"] for c in select_cols] + [sub_col["name"]],
    )

def gen_view_select_not_in_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    filter_candidates = [c for c in columns if c["kind"] in ("integer", "temporal", "bool")]
    # filter_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal", "bool")]
    if not filter_candidates:
        return gen_view_select_where(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    sub_col = random.choice(filter_candidates)
    sub_pred_col = random.choice(filter_candidates)

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    subquery = (
        f"SELECT {qualified_name('i', sub_col['name'])} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {gen_predicate_on_ref(sub_pred_col, 'i')}"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE {qualified_name('o', sub_col['name'])} NOT IN ({subquery})"
    )
    return make_query(
        sql,
        "view_not_in_subquery_select",
        ["view_query", "projection", "where", "subquery", "not_in_subquery"],
        [c["name"] for c in select_cols] + [sub_col["name"]],
    )


def gen_view_select_not_exists_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_where(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    join_col = random.choice(join_candidates)

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    exists_sql = (
        f"SELECT 1 FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)} "
        f"AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE NOT EXISTS ({exists_sql})"
    )
    return make_query(
        sql,
        "view_not_exists_subquery_select",
        ["view_query", "projection", "where", "subquery", "not_exists_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_view_select_right_join(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_where(view_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]
    order_clause = build_order_by_clause(columns, ["a", "b"])

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('a')} "
        f"RIGHT JOIN {quote_ident(view_name)} AS {quote_ident('b')} "
        f"ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')} "
        f"{order_clause} "
        f"LIMIT 20"
    )
    return make_query(
        sql,
        "view_right_join_select",
        ["view_query", "projection", "right_join", "where", "order_by", "stable_order", "limit"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_view_select_project_scalar_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    if not numeric_like:
        return gen_view_select_where(view_name, columns)

    join_col = random.choice(numeric_like)
    value_col = random.choice(numeric_like)
    outer_cols = random.sample(columns, random.randint(1, min(3, len(columns))))

    outer_exprs = [gen_expr_on_ref(c, "o") for c in outer_cols]
    scalar_expr = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)})"
    )

    sql = (
        f"SELECT {', '.join(outer_exprs + [scalar_expr])} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'o')}"
    )
    return make_query(
        sql,
        "view_project_scalar_subquery_select",
        ["view_query", "projection", "where", "subquery", "project_scalar_subquery"],
        [c["name"] for c in outer_cols] + [join_col["name"], value_col["name"]],
    )


def gen_view_select_exists_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_where(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    join_col = random.choice(join_candidates)

    select_exprs = [gen_expr_on_ref(c, "o") for c in select_cols]
    exists_sql = (
        f"SELECT 1 FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)} "
        f"AND {gen_predicate_on_ref(random.choice(columns), 'i')}"
    )

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE EXISTS ({exists_sql})"
    )
    return make_query(
        sql,
        "view_exists_subquery_select",
        ["view_query", "projection", "where", "subquery", "exists_subquery"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_view_select_scalar_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    numeric_like = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]
    if not numeric_like:
        return gen_view_select_where(view_name, columns)

    join_col = random.choice(numeric_like)
    value_col = random.choice(numeric_like)
    outer_cols = random.sample(columns, random.randint(1, min(3, len(columns))))

    outer_exprs = [gen_expr_on_ref(c, "o") for c in outer_cols]
    scalar_expr = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {build_join_condition('o', 'i', join_col)})"
    )

    sql = (
        f"SELECT {', '.join(outer_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('o')} "
        f"WHERE {qualified_name('o', value_col['name'])} <=> {scalar_expr}"
    )

    return make_query(
        sql,
        "view_scalar_subquery_select",
        ["view_query", "projection", "where", "subquery", "scalar_subquery"],
        [c["name"] for c in outer_cols] + [join_col["name"], value_col["name"]],
    )


def gen_view_select_self_join(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_where(view_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]
    order_clause = build_order_by_clause(columns, ["a", "b"])

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('a')} "
        f"JOIN {quote_ident(view_name)} AS {quote_ident('b')} "
        f"ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "
        f"{order_clause} "
        f"LIMIT 20"
    )
    return make_query(
        sql,
        "view_self_join_select",
        ["view_query", "projection", "join", "where", "order_by", "stable_order", "limit"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_view_select_left_join(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_where(view_name, columns)

    join_col = random.choice(join_candidates)
    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_exprs = [gen_expr_on_ref(c, random.choice(["a", "b"])) for c in select_cols]
    order_clause = build_order_by_clause(columns, ["a", "b"])

    sql = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {quote_ident(view_name)} AS {quote_ident('a')} "
        f"LEFT JOIN {quote_ident(view_name)} AS {quote_ident('b')} "
        f"ON {build_join_condition('a', 'b', join_col)} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'a')} "
        f"{order_clause} "
        f"LIMIT 20"
    )
    return make_query(
        sql,
        "view_left_join_select",
        ["view_query", "projection", "left_join", "where", "order_by", "stable_order", "limit"],
        [c["name"] for c in select_cols] + [join_col["name"]],
    )


def gen_view_select_derived_table(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    inner_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    inner_items: List[str] = []
    derived_cols: List[ColumnMeta] = []

    for idx, col in enumerate(inner_cols):
        expr = gen_expr(col, columns)
        alias = f"d_{idx}"
        kind = infer_expr_kind(col, expr)
        inner_items.append(f"{expr} AS {quote_ident(alias)}")
        derived_cols.append({
            "name": alias,
            "col_type": infer_expr_col_type(col, expr, kind),
            "kind": kind,
            "samples": [],
        })

    safe_derived_cols = get_safe_derived_cols(derived_cols)

    if not safe_derived_cols:
        outer_pick = random.sample(derived_cols, random.randint(1, min(4, len(derived_cols))))
    else:
        outer_pick = random.sample(safe_derived_cols, random.randint(1, min(4, len(safe_derived_cols))))

    outer_items: List[str] = []
    outs: List[ColumnMeta] = []

    for idx, col in enumerate(outer_pick):
        if col["kind"] in DERIVED_SAFE_KINDS:
            expr = gen_expr_for_derived(col, safe_derived_cols if safe_derived_cols else outer_pick)
            kind = infer_expr_kind(col, expr)
        else:
            expr = quote_ident(col["name"])
            kind = col["kind"]

        alias = f"vd_{idx}"
        outer_items.append(f"{expr} AS {quote_ident(alias)}")
        outs.append({
            "name": alias,
            "col_type": kind,
            "kind": kind,
            "samples": [],
        })

    inner_order_clause = build_order_by_clause(columns)
    sql = (
        f"SELECT {', '.join(item for item in outer_items)} "
        f"FROM (SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"{inner_order_clause} "
        f"LIMIT 20) AS {quote_ident('d')}"
    )

    features = ["view_query", "projection", "derived_table", "where", "limit"]
    if inner_order_clause:
        features.extend(["order_by", "stable_order"])

    if random.random() < 0.5 and safe_derived_cols:
        sql += f" WHERE {gen_where_clause_for_derived(safe_derived_cols)}"
        features.append("outer_filter")

    return make_query(
        sql,
        "view_derived_table_select",
        features,
        [c["name"] for c in inner_cols],
        outs,
    )

def gen_view_select_union_group_by(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    group_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "bool", "temporal", "json", "geometry")]
    agg_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

    if not group_candidates:
        return gen_view_select_union(view_name, columns)

    key_pairs = gen_group_key_exprs(group_candidates, max_keys=2)
    used_cols = [col["name"] for col, _ in key_pairs]

    agg_col = None
    chosen_aggs = ["COUNT(*)"]
    if agg_candidates:
        usable_agg = [c for c in agg_candidates if c["name"] not in set(used_cols)] or agg_candidates
        agg_col = random.choice(usable_agg)
        used_cols.append(agg_col["name"])
        agg_pool = gen_agg_exprs(agg_col)
        chosen_aggs = random.sample(agg_pool, random.randint(1, min(2, len(agg_pool))))

    select_key_exprs = [f"{expr} AS {quote_ident(f'gk{i}')}" for i, (_, expr) in enumerate(key_pairs)]
    group_aliases = ", ".join(quote_ident(f"gk{i}") for i in range(len(key_pairs)))
    select_list = ", ".join(select_key_exprs + chosen_aggs)

    features = ["view_query", "projection", "where", "union", "group_by", "aggregate"]

    left_sql = (
        f"SELECT {select_list} FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"GROUP BY {group_aliases}"
    )
    left_has_having = random.random() < 0.6
    if left_has_having:
        left_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

    right_sql = (
        f"SELECT {select_list} FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"GROUP BY {group_aliases}"
    )
    right_has_having = random.random() < 0.6
    if right_has_having:
        right_sql += f" HAVING {gen_composite_having_clause(agg_col)}"

    if left_has_having or right_has_having:
        features.append("having")

    sql = f"{left_sql} UNION {right_sql}"
    return make_query(
        sql,
        "view_union_group_by_select",
        features,
        used_cols,
    )


def gen_view_select_derived_join(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    if not join_candidates:
        return gen_view_select_self_join(view_name, columns)

    join_col = random.choice(join_candidates)

    inner_items: List[str] = [f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"]
    derived_cols: List[ColumnMeta] = [{
        "name": "d_join",
        "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
        "kind": join_col["kind"],
        "samples": [],
    }]

    other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
    if other_inner_cols:
        chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
        for idx, col in enumerate(chosen_inner):
            expr = gen_expr(col, columns)
            alias = f"d_{idx}"
            inner_items.append(f"{expr} AS {quote_ident(alias)}")
            derived_cols.append({
                "name": alias,
                "col_type": str(col.get("col_type", "")) or col["kind"],
                "kind": infer_expr_kind(col, expr),
                "samples": [],
            })

    d_join_ref = qualified_name("d", "d_join")
    b_join_ref = qualified_name("b", join_col["name"])
    join_cond = build_join_condition_by_refs(d_join_ref, b_join_ref, join_col["kind"])

    outer_items: List[str] = []
    chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
    for col in chosen_d_cols:
        outer_items.append(qualified_name("d", col["name"]))

    chosen_b_cols = random.sample(columns, random.randint(1, min(2, len(columns))))
    for col in chosen_b_cols:
        outer_items.append(gen_expr_on_ref(col, "b"))

    inner_order_clause = build_order_by_clause(columns)
    sql = (
        f"SELECT {', '.join(outer_items)} "
        f"FROM (SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"{inner_order_clause} "
        f"LIMIT 20) AS {quote_ident('d')} "
        f"JOIN {quote_ident(view_name)} AS {quote_ident('b')} "
        f"ON {join_cond} "
        f"WHERE {gen_predicate_on_ref(random.choice(columns), 'b')}"
    )

    features = ["view_query", "projection", "derived_table", "join", "where", "limit"]
    if inner_order_clause:
        features.extend(["order_by", "stable_order"])

    return make_query(
        sql,
        "view_derived_join_select",
        features,
        [c["name"] for c in columns],
    )


def gen_view_select_derived_scalar_subquery(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    join_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "string", "temporal", "bool")]
    value_candidates = [c for c in columns if c["kind"] in ("integer", "floating", "temporal")]

    if not join_candidates or not value_candidates:
        return gen_view_select_scalar_subquery(view_name, columns)

    join_col = random.choice(join_candidates)
    value_col = random.choice(value_candidates)

    inner_items: List[str] = [f"{quote_ident(join_col['name'])} AS {quote_ident('d_join')}"]
    derived_cols: List[ColumnMeta] = [{
        "name": "d_join",
        "col_type": str(join_col.get("col_type", "")) or join_col["kind"],
        "kind": join_col["kind"],
        "samples": [],
    }]

    other_inner_cols = [c for c in columns if c["name"] != join_col["name"]]
    if other_inner_cols:
        chosen_inner = random.sample(other_inner_cols, random.randint(1, min(3, len(other_inner_cols))))
        for idx, col in enumerate(chosen_inner):
            expr = gen_expr(col, columns)
            alias = f"d_{idx}"
            inner_items.append(f"{expr} AS {quote_ident(alias)}")
            derived_cols.append({
                "name": alias,
                "col_type": str(col.get("col_type", "")) or col["kind"],
                "kind": infer_expr_kind(col, expr),
                "samples": [],
            })

    outer_items: List[str] = []
    chosen_d_cols = random.sample(derived_cols, random.randint(1, min(2, len(derived_cols))))
    for col in chosen_d_cols:
        outer_items.append(qualified_name("d", col["name"]))

    d_join_ref = qualified_name("d", "d_join")
    i_join_ref = qualified_name("i", join_col["name"])
    corr_cond = build_join_condition_by_refs(d_join_ref, i_join_ref, join_col["kind"])

    scalar_sql = (
        f"(SELECT MAX({qualified_name('i', value_col['name'])}) "
        f"FROM {quote_ident(view_name)} AS {quote_ident('i')} "
        f"WHERE {corr_cond})"
    )
    outer_items.append(scalar_sql)

    inner_order_clause = build_order_by_clause(columns)
    sql = (
        f"SELECT {', '.join(outer_items)} "
        f"FROM (SELECT {', '.join(inner_items)} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {gen_where_clause(columns)} "
        f"{inner_order_clause} "
        f"LIMIT 20) AS {quote_ident('d')} "
        f"WHERE {qualified_name('d', 'd_join')} IS NOT NULL"
    )

    features = ["view_query", "projection", "derived_table", "where", "scalar_subquery", "limit"]
    if inner_order_clause:
        features.extend(["order_by", "stable_order"])

    return make_query(
        sql,
        "view_derived_scalar_subquery_select",
        features,
        [c["name"] for c in columns],
    )

def gen_view_select_window(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    q = gen_select_window(view_name, columns, alias_prefix="vwf")
    q["category"] = "view_window_select"
    q["features"] = ["view_query"] + q["features"]
    return q


def gen_view_select_agg_outer(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    q = gen_select_agg_outer(view_name, columns)
    q["category"] = "view_agg_outer_select"
    q["features"] = ["view_query"] + q["features"]
    return q


def shape_literal_for_col(col: ColumnMeta) -> str:
    kind = col["kind"]
    col_type = str(col.get("col_type", "")).upper()

    if kind in ("integer", "floating", "bool", "bit"):
        return random.choice([
            "NULL", "0", "1", "-1",
            str(random.randint(-100, 100)),
            f"{random.uniform(-1e6, 1e6):.6e}",
        ])

    if kind == "string":
        return random.choice([
            "NULL", "''", "'0'", "'1'", "'A'", "'L'", "'V'", "'U'", "'N'",
        ])

    if kind == "temporal":
        if col_type == "TIME":
            return random.choice(["NULL", "'00:00:00'", "'12:00:00'", "'23:59:59'"])
        if col_type == "YEAR":
            return random.choice(["NULL", "1970", "2000", "2025"])
        return random.choice([
            "NULL",
            "'1970-01-02 00:00:00'",
            "'2000-01-01 00:00:00'",
            "'2025-12-31 23:59:59'",
        ])

    return "NULL"


def gen_shape_bool_atom(columns: List[ColumnMeta]) -> str:
    col = random.choice(columns)
    name = quote_ident(col["name"])
    kind = col["kind"]

    if kind == "string":
        if is_enum_or_set_col(col):
            return random.choice(enum_set_predicates(name, col))

        s = safe_string_ref(name)
        lit = random.choice(["''", "'0'", "'1'", "'A'", "'L'", "'V'", "'U'", "'N'"])
        return random.choice([
            f"{s} IS NULL",
            f"{s} IS NOT NULL",
            f"{s} = {lit}",
            f"{s} != {lit}",
            f"{s} <=> {lit}",
            f"{s} LIKE '%A%'",
            f"{s} NOT LIKE '%A%'",
            f"LENGTH({s}) >= 0",
        ])

    lit = shape_literal_for_col(col)

    if kind == "temporal":
        return random.choice([
            f"{name} IS NULL",
            f"{name} IS NOT NULL",
            f"{name} <=> {lit}",
            f"{name} = {lit}",
            f"{name} != {lit}",
        ])

    if kind in ("json", "geometry", "binary"):
        return random.choice([
            f"{name} IS NULL",
            f"{name} IS NOT NULL",
            f"{name} <=> NULL",
        ])

    if kind == "floating":
        return random.choice([
            f"{name} IS NULL",
            f"{name} IS NOT NULL",
            f"CAST({name} AS DOUBLE) = CAST({lit} AS DOUBLE)",
            f"CAST({name} AS DOUBLE) != CAST({lit} AS DOUBLE)",
            f"CAST({name} AS DOUBLE) <=> CAST({lit} AS DOUBLE)",
            f"ABS(CAST({name} AS DOUBLE)) < 1000000e0",
            f"CAST({name} AS DOUBLE) BETWEEN -1000000e0 AND 1000000e0",
        ])

    if kind in ("integer", "bit", "bool"):
        return random.choice([
            f"{name} IS NULL",
            f"{name} IS NOT NULL",
            f"{name} = {lit}",
            f"{name} != {lit}",
            f"{name} <=> {lit}",
            f"({name} <> 0)",
            f"({name} = 0)",
        ])

    return random.choice([
        f"{name} IS NULL",
        f"{name} IS NOT NULL",
        f"{name} = {lit}",
        f"{name} != {lit}",
        f"{name} <=> {lit}",
    ])


def gen_simple_shape_expr(columns: List[ColumnMeta], depth: int = 2) -> str:
    safe_cols = [
        c for c in columns
        if c["kind"] in ("integer", "floating", "string", "temporal", "bool", "bit")
    ]

    if not safe_cols:
        return "1"

    if depth <= 0:
        return gen_shape_bool_atom(safe_cols)

    op = random.choice(["cmp", "and", "or", "case"])

    if op == "cmp":
        left = gen_shape_bool_atom(safe_cols)
        right = gen_shape_bool_atom(safe_cols)
        return f"(({left}) {random.choice(['=', '!=', '<=>'])} ({right}))"

    if op == "and":
        return (
            f"({gen_simple_shape_expr(safe_cols, depth - 1)}) "
            f"AND ({gen_simple_shape_expr(safe_cols, depth - 1)})"
        )

    if op == "or":
        return (
            f"({gen_simple_shape_expr(safe_cols, depth - 1)}) "
            f"OR ({gen_simple_shape_expr(safe_cols, depth - 1)})"
        )

    return (
        f"(CASE WHEN {gen_simple_shape_expr(safe_cols, depth - 1)} "
        f"THEN TRUE ELSE FALSE END)"
    )

def gen_shape_extra_condition(columns: List[ColumnMeta]) -> str:
    safe_cols = [
        c for c in columns
        if c["kind"] in ("integer", "floating", "string", "temporal", "bool", "bit")
    ]

    if not safe_cols:
        return "1"

    col = random.choice(safe_cols)
    name = quote_ident(col["name"])
    kind = col["kind"]

    if kind == "floating":
        x = f"CAST({name} AS DOUBLE)"
        return random.choice([
            f"({x} = {x})",
            f"({x} != {x})",
            f"({x} <=> {x})",
            f"({x} < 1000000e0)",
            f"({x} > -1000000e0)",
            f"(ABS({x}) < 1000000e0)",
        ])

    if kind in ("integer", "bit", "bool"):
        op = random.choice(["=", "!=", "<=>", "<", "<=", ">", ">="])
        return f"({name} {op} {name})"

    if kind == "string":
        op = random.choice(["=", "!=", "<=>"])
        s = safe_string_ref(name)
        return f"(BINARY {s} {op} BINARY {s})"

    if kind == "temporal":
        op = random.choice(["=", "!=", "<=>", "<", "<=", ">", ">="])
        return f"({name} {op} {name})"

    return f"{name} IS NOT NULL"

def gen_view_select_nested_in_shape(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    if len(columns) < 2:
        return gen_view_select_where(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_list = ", ".join(quote_ident(c["name"]) for c in select_cols)

    sub_candidates = [
        c for c in columns
        if c["kind"] in ("integer", "string", "temporal", "bool", "bit")
        # if c["kind"] in ("integer", "floating", "string", "temporal", "bool", "bit")
    ]

    if not sub_candidates:
        return gen_view_select_case_where_shape(view_name, columns)

    sub_col = random.choice(sub_candidates)
    sub_name = quote_ident(sub_col["name"])

    outer_expr = gen_simple_shape_expr(columns, depth=2)
    inner_expr = gen_simple_shape_expr(columns, depth=2)
    deep_expr = gen_simple_shape_expr(columns, depth=1)

    op1 = random.choice(["IN", "NOT IN"])
    op2 = random.choice(["IN", "NOT IN"])

    sql = (
        f"SELECT {select_list} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE ({outer_expr}) {op1} ("
        f"SELECT {sub_name} FROM {quote_ident(view_name)} "
        f"WHERE ({inner_expr}) {op2} ("
        f"SELECT {sub_name} FROM {quote_ident(view_name)} "
        f"WHERE {deep_expr}"
        f"))"
    )

    if random.random() < 0.5:
        sql += f" AND ({gen_shape_extra_condition(columns)})"

    features = [
        "view_query",
        "projection",
        "where",
        "subquery",
        "nested_subquery",
        "similar_log_shape",
    ]
    if op1 == "IN" or op2 == "IN":
        features.append("in_subquery")
    if op1 == "NOT IN" or op2 == "NOT IN":
        features.append("not_in_subquery")

    return make_query(
        sql,
        "view_nested_in_shape_select",
        features,
        [c["name"] for c in select_cols] + [sub_col["name"]],
    )


def gen_view_select_case_where_shape(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    if not columns:
        return gen_view_select_basic(view_name, columns)

    select_cols = random.sample(columns, random.randint(1, min(4, len(columns))))
    select_list = ", ".join(quote_ident(c["name"]) for c in select_cols)

    case_expr = (
        f"(CASE WHEN {gen_simple_shape_expr(columns, depth=2)} "
        f"THEN ('1') ELSE ('0') END)"
    )

    extra_cond = gen_shape_extra_condition(columns)

    sql = (
        f"SELECT {select_list} "
        f"FROM {quote_ident(view_name)} "
        f"WHERE {case_expr} "
        f"AND ({extra_cond})"
    )

    return make_query(
        sql,
        "view_case_where_shape_select",
        [
            "view_query",
            "projection",
            "where",
            "case_when",
            "similar_log_shape",
        ],
        [c["name"] for c in select_cols],
    )

def generate_random_select_from_view(view_name: str, columns: List[ColumnMeta]) -> QueryInfo:
    generators = [
        gen_view_select_basic,
        gen_view_select_where,
        gen_view_select_order_limit,
        gen_view_select_group_by,

        gen_view_select_distinct,
        gen_view_select_union_all,
        gen_view_select_union,
        gen_view_select_union_group_by,
        gen_view_select_in_subquery,
        gen_view_select_not_in_subquery,
        gen_view_select_exists_subquery,
        gen_view_select_not_exists_subquery,
        gen_view_select_scalar_subquery,
        gen_view_select_project_scalar_subquery,
        gen_view_select_self_join,
        gen_view_select_left_join,
        gen_view_select_right_join,
        gen_view_select_derived_table,
        gen_view_select_derived_join,
        gen_view_select_derived_scalar_subquery,
        gen_view_select_window,
        gen_view_select_agg_outer,

        gen_view_select_nested_in_shape,
        gen_view_select_case_where_shape,
    ]
    chosen = choose_uniform(generators)
    return chosen(view_name, columns)

def create_view_from_query(cursor, view_name: str, query_info: QueryInfo) -> str:
    cursor.execute(f"DROP VIEW IF EXISTS {quote_ident(view_name)}")
    create_view_sql = f"CREATE VIEW {quote_ident(view_name)} AS {query_info['sql']}"
    cursor.execute(create_view_sql)
    return create_view_sql

def to_text(x: Any) -> str:
    if isinstance(x, bytes):
        return x.decode("utf-8", errors="replace")
    if isinstance(x, bytearray):
        return bytes(x).decode("utf-8", errors="replace")
    return str(x)

def get_view_columns(cursor, view_name: str) -> List[ColumnMeta]:
    cursor.execute(f"DESCRIBE {quote_ident(view_name)}")
    rows = cursor.fetchall()

    result: List[ColumnMeta] = []
    for row in rows:
        field_name = to_text(row[0])
        type_str = to_text(row[1])

        meta: ColumnMeta = {
            "name": field_name,
            "col_type": type_str,
            "kind": infer_kind(type_str),
            "samples": [],
        }

        if type_str.upper().strip().startswith(("ENUM(", "SET(")):
            meta["options"] = parse_enum_set_options(type_str)

        result.append(meta)

    return result


def collect_view_samples(cursor, view_name: str, view_columns: List[ColumnMeta], limit_rows: int = 20) -> None:
    cursor.execute(f"SELECT * FROM {quote_ident(view_name)} LIMIT {limit_rows}")
    rows = cursor.fetchall()
    for row in rows:
        for idx, value in enumerate(row):
            if idx < len(view_columns):
                limited_add_sample(view_columns[idx], value)


def safe_env_value(x) -> str:
    if x is None:
        return "NULL"
    return str(x).encode("unicode_escape", errors="backslashreplace").decode("ascii")


def execute_and_preview(cursor, sql: str) -> List[Tuple[Any, ...]]:
    cursor.execute(sql)
    rows = cursor.fetchall()
    return rows


def log_failed_query(
    create_table_sql: str,
    source_query: Optional[QueryInfo],
    create_view_sql: Optional[str],
    final_query: Optional[QueryInfo],
    err: Exception,
) -> None:
    print_section("ERROR")
    print("[CREATE TABLE SQL]")
    print(create_table_sql)

    if source_query is not None:
        print("\n[SOURCE QUERY CATEGORY]")
        print(source_query.get("category"))
        print("[SOURCE QUERY REQUESTED TYPE]")
        print(source_query.get("requested_type"))
        print("[SOURCE QUERY ACTUAL TYPE]")
        print(source_query.get("actual_type"))
        print("[SOURCE QUERY FEATURES]")
        print(source_query.get("features"))
        print("[SOURCE QUERY SQL]")
        print(source_query["sql"])



    if create_view_sql is not None:
        print("\n[CREATE VIEW SQL]")
        print(create_view_sql)

    if final_query is not None:
        print("\n[FINAL QUERY CATEGORY]")
        print(final_query.get("category"))
        print("[FINAL QUERY FEATURES]")
        print(final_query.get("features"))
        print("[FINAL QUERY SQL]")
        print(final_query["sql"])

    print("\n[ERROR]")
    print(err)
    print("=" * 60)



def write_inconsistency_log(
    path: str,
    env_snapshot: str,
    create_table_sql: str,
    insert_sqls: List[str],
    source_query: QueryInfo,
    create_view_sql: str,
    final_query: QueryInfo,
    select_for_view: str,
    select_from_view: str,
    cte_sql: str,
    temp_drop_sqls: List[str],
    temp_create_sqls: List[str],
    temp_select: str,
    view_results: List[Tuple[Any, ...]],
    cte_results: List[Tuple[Any, ...]],
    temp_results: List[Tuple[Any, ...]],
    testcase_id: int,
    db_num: int,
    successful_view_idx: int,
    query_idx: int,
) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(env_snapshot)
        f.write("\n")

        f.write(f"[TESTCASE_ID]: {testcase_id}\n")
        f.write(f"[DB_NUM]: {db_num}\n")
        f.write(f"[VIEW_INDEX]: {successful_view_idx}\n")
        f.write(f"[QUERY_INDEX]: {query_idx}\n")
        f.write("\n")

        f.write(f"[SOURCE_QUERY_CATEGORY]: {source_query.get('category')}\n")
        f.write(f"[SOURCE_QUERY_REQUESTED_TYPE]: {source_query.get('requested_type')}\n")
        f.write(f"[SOURCE_QUERY_ACTUAL_TYPE]: {source_query.get('actual_type')}\n")
        f.write(f"[SOURCE_QUERY_FEATURES]: {source_query.get('features')}\n")

        f.write(f"[FINAL_QUERY_CATEGORY]: {final_query.get('category')}\n")
        f.write(f"[FINAL_QUERY_FEATURES]: {final_query.get('features')}\n")
        f.write("\n")

        f.write(f"[VIEW_row]: {len(view_results)}\n")
        f.write(f"[CTE_row]: {len(cte_results)}\n")
        f.write(f"[TEMP_T_row]: {len(temp_results)}\n")
        f.write("\n")

        f.write(str(view_results))
        f.write("\n=================\n")
        f.write(str(cte_results))
        f.write("\n=================\n")
        f.write(str(temp_results))
        f.write("\n")

        f.write("DROP TABLE IF EXISTS t0;\n")
        f.write("DROP VIEW IF EXISTS v0;\n")
        for s in temp_drop_sqls:
            f.write(f"{s};\n")

        f.write(create_table_sql)
        f.write("\n")

        for sql_line in insert_sqls:
            f.write(sql_line)
            f.write("\n")

        f.write(f"{select_for_view};\n")
        f.write(f"{create_view_sql};\n")
        f.write(f"{select_from_view};\n")
        f.write(f"{cte_sql};\n")

        for s in temp_create_sqls:
            f.write(f"{s};\n")

        f.write(f"{temp_select};\n")

def write_error_log(
    path: str,
    env_snapshot: str,
    create_table_sql: str,
    insert_sqls: List[str],
    source_query: Optional[QueryInfo],
    create_view_sql: Optional[str],
    final_query: Optional[QueryInfo],
    err: Exception,
) -> None:
    with open(path, "w", encoding="utf-8") as f:
        if env_snapshot:
            f.write(env_snapshot)
            f.write("\n")

        f.write("[ERROR]\n")
        f.write(str(err))
        f.write("\n\n")

        if create_table_sql:
            f.write("[CREATE TABLE SQL]\n")
            f.write(create_table_sql)
            f.write("\n\n")

        if insert_sqls:
            f.write("[INSERT SQLS]\n")
            for sql_line in insert_sqls:
                f.write(sql_line)
                f.write("\n")
            f.write("\n")

        if source_query is not None:
            f.write(f"[SOURCE QUERY CATEGORY]: {source_query.get('category')}\n")
            f.write(f"[SOURCE QUERY REQUESTED TYPE]: {source_query.get('requested_type')}\n")
            f.write(f"[SOURCE QUERY ACTUAL TYPE]: {source_query.get('actual_type')}\n")
            f.write(f"[SOURCE QUERY FEATURES]: {source_query.get('features')}\n")
            f.write("[SOURCE QUERY SQL]\n")
            f.write(source_query.get("sql", ""))
            f.write("\n\n")

        if create_view_sql is not None:
            f.write("[CREATE VIEW SQL]\n")
            f.write(create_view_sql)
            f.write("\n\n")

        if final_query is not None:
            f.write(f"[FINAL QUERY CATEGORY]: {final_query.get('category')}\n")
            f.write(f"[FINAL QUERY FEATURES]: {final_query.get('features')}\n")
            f.write("[FINAL QUERY SQL]\n")
            f.write(final_query.get("sql", ""))
            f.write("\n")

def build_random_columns() -> Tuple[List[ColumnMeta], str]:
    num_columns = random.randint(1, 5)
    columns_info: List[ColumnMeta] = []
    column_defs: List[str] = []

    choices = list(STATIC_TYPE_MAPPINGS.keys()) + [
        "BIT", "DECIMAL", "CHAR", "VARCHAR", "BINARY", "VARBINARY", "ENUM", "SET"
    ]

    for i in range(num_columns):
        selected = random.choice(choices)
        extra_meta: Dict[str, Any] = {}

        if selected == "BIT":
            col_type, fmt, gen, extra_meta = generate_bit_info()
        elif selected == "DECIMAL":
            col_type, fmt, gen, extra_meta = get_dynamic_decimal()
        elif selected == "CHAR":
            col_type, fmt, gen, extra_meta = get_dynamic_char()
        elif selected == "VARCHAR":
            col_type, fmt, gen, extra_meta = get_dynamic_varchar()
        elif selected == "BINARY":
            col_type, fmt, gen, extra_meta = get_dynamic_binary()
        elif selected == "VARBINARY":
            col_type, fmt, gen, extra_meta = get_dynamic_varbinary()
        elif selected == "ENUM":
            col_type, fmt, gen, extra_meta = get_dynamic_enum()
        elif selected == "SET":
            col_type, fmt, gen, extra_meta = get_dynamic_set()
        else:
            col_type = selected
            fmt = STATIC_TYPE_MAPPINGS[selected]["fmt"]
            gen = STATIC_TYPE_MAPPINGS[selected]["gen"]

        meta: ColumnMeta = {
            "name": f"c{i}",
            "fmt": fmt,
            "gen": gen,
            "col_type": col_type,
            "kind": infer_kind(col_type),
            "samples": [],
        }
        meta.update(extra_meta)

        columns_info.append(meta)
        if col_type.upper() == "TIMESTAMP":
            column_defs.append(f"    {quote_ident(meta['name'])} {col_type} NULL DEFAULT NULL")
        else:
            column_defs.append(f"    {quote_ident(meta['name'])} {col_type}")

    create_table_sql_template = "CREATE TABLE {table_name} (\n" + ",\n".join(column_defs) + "\n);"
    return columns_info, create_table_sql_template

def cleanup_cursor_state(conn, cursor) -> None:
    if cursor is not None:
        try:
            while True:
                try:
                    cursor.fetchall()
                except Exception:
                    pass

                try:
                    has_next = cursor.nextset()
                except Exception:
                    has_next = None

                if not has_next:
                    break
        except Exception:
            pass

    if conn is not None:
        try:
            conn.consume_results()
        except Exception:
            pass
        try:
            conn.rollback()
        except Exception:
            pass

def drop_database_with_fresh_conn(db_name: str, db_config: Dict[str, Any]) -> None:
    admin_conn = None
    admin_cursor = None
    try:
        admin_conn = mysql.connector.connect(
            **db_config,
            database="mysql",
            use_unicode=False,
            use_pure=True,
            connection_timeout=5,
            autocommit=True,
        )
        admin_cursor = admin_conn.cursor(buffered=True)
        try:
            admin_cursor.execute("SET SESSION lock_wait_timeout = 3")
        except Exception:
            pass

        admin_cursor.execute("USE mysql")
        admin_cursor.execute(f"DROP DATABASE IF EXISTS {quote_ident(db_name)}")
        print(f"clean db: {db_name}")

    except Exception as e:
        print(f"clean db failed: {e}")

    finally:
        if admin_cursor is not None:
            try:
                admin_cursor.close()
            except Exception:
                pass
        if admin_conn is not None and admin_conn.is_connected():
            try:
                admin_conn.close()
            except Exception:
                pass


def generate_table_view_and_query(
    db_num: int,
    non_empty_view_target: int = 2,
    final_view_query_count: int = 5,
) -> Dict[str, int]:
    db_config = {
        "host": "127.0.0.1",
        "port": 10114,
        "user": "root@test",
        "password": "root2026",
    }

    conn = None
    cursor = None

    db_name = f"database{db_num}"
    table_name = "t0"
    view_name = "v0"

    create_table_sql = ""
    source_query: Optional[QueryInfo] = None
    create_view_sql: Optional[str] = None
    final_query: Optional[QueryInfo] = None

    env_snapshot = ""
    insert_sqls: List[str] = []
    error_case_count = 0

    stats = {
        "source_view_count": 0,
        "testcase_count": 0,
        "consistent_count": 0,
        "view_temp_cte_count": 0,
        "view_cte_temp_count": 0,
        "cte_temp_view_count": 0,
        "all_diff_count": 0,
        "error_count": 0,
        "skip_temp_view_cte_equal_count": 0,
        "skip_temp_view_cte_diff_count": 0,
    }

    stats.update(init_pair_stats())

    try:
        conn = mysql.connector.connect(
            **db_config,
            use_unicode=False,
            use_pure=True,
        )
        cursor = conn.cursor(buffered=True)

        # cursor.execute("SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        # cursor.execute("SET SESSION collation_connection = 'utf8mb4_0900_ai_ci'")
        # cursor.execute("SET SESSION character_set_results = 'utf8mb4'")

        #

        cursor.execute(f"DROP DATABASE IF EXISTS {quote_ident(db_name)}")
        cursor.execute(
            f"CREATE DATABASE {quote_ident(db_name)} "
            # f"DEFAULT CHARACTER SET utf8mb4 "
            # f"COLLATE utf8mb4_0900_ai_ci"
        )
        cursor.execute(f"USE {quote_ident(db_name)}")
        cursor.execute("SET NAMES utf8mb4")
        # cursor.execute("SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        cursor.execute("SET SESSION group_concat_max_len = 1048576")
        # cursor.execute("SET SESSION max_execution_time = 60000")

        # env_snapshot = collect_env_snapshot(cursor)

        cursor.execute(f"DROP TABLE IF EXISTS {quote_ident(table_name)}")
        cursor.execute(f"DROP VIEW IF EXISTS {quote_ident(view_name)}")

        columns_info, create_table_template = build_random_columns()
        create_table_sql = create_table_template.format(table_name=quote_ident(table_name))
        cursor.execute(create_table_sql)

        insert_cols = ", ".join(quote_ident(c["name"]) for c in columns_info)
        placeholders = ", ".join(c["fmt"] for c in columns_info)
        insert_sql = f"INSERT INTO {quote_ident(table_name)} ({insert_cols}) VALUES ({placeholders})"

        row_count = random.randint(1, 20)
        insert_sqls: List[str] = []

        for _ in range(row_count):
            base_row = [col["gen"]() for col in columns_info]
            row_data = tuple(v if random.random() > 0.2 else None for v in base_row)
            cursor.execute(insert_sql, row_data)

            for idx, value in enumerate(row_data):
                limited_add_sample(columns_info[idx], value)

            insert_sqls.append(str(cursor.statement) + ";")

        conn.commit()

        successful_views = 0
        error_seq = 0
        view_attempts = 0
        max_view_attempts = 10
        while successful_views < non_empty_view_target and view_attempts < max_view_attempts:
            view_attempts += 1
            final_query = None
            source_query = None
            create_view_sql = None

            try:
                source_query = generate_source_query_for_view(table_name, columns_info)
                create_view_sql = create_view_from_query(cursor, view_name, source_query)

                view_columns = get_view_columns(cursor, view_name)
                source_query["output_columns"] = view_columns
                if "output_columns_from_describe" not in source_query["features"]:
                    source_query["features"].append("output_columns_from_describe")

                collect_view_samples(cursor, view_name, view_columns, limit_rows=20)
                cursor.execute(f"SELECT * FROM {quote_ident(view_name)}")
                rows = cursor.fetchall()


            except mysql.connector.Error as err:
                cleanup_cursor_state(conn, cursor)
                error_seq += 1
                error_case_count += 1
                stats["error_count"] += 1
                write_error_log(
                    path=f"./log/ERROR/{db_name}_fail_{error_seq}.txt",
                    env_snapshot=env_snapshot,
                    create_table_sql=create_table_sql,
                    insert_sqls=insert_sqls,
                    source_query=source_query,
                    create_view_sql=create_view_sql,
                    final_query=final_query,
                    err=err,
                )
                log_failed_query(
                    create_table_sql=create_table_sql,
                    source_query=source_query,
                    create_view_sql=create_view_sql,
                    final_query=final_query,
                    err=err,
                )
                try:
                    cursor.close()
                except Exception:
                    pass
                cursor = conn.cursor(buffered=True)
                continue


            except Exception as err:
                cleanup_cursor_state(conn, cursor)
                error_seq += 1
                error_case_count += 1
                stats["error_count"] += 1
                write_error_log(
                    path=f"./log/ERROR/{db_name}_fail_{error_seq}.txt",
                    env_snapshot=env_snapshot,
                    create_table_sql=create_table_sql,
                    insert_sqls=insert_sqls,
                    source_query=source_query,
                    create_view_sql=create_view_sql,
                    final_query=final_query,
                    err=err,
                )
                log_failed_query(
                    create_table_sql=create_table_sql,
                    source_query=source_query,
                    create_view_sql=create_view_sql,
                    final_query=final_query,
                    err=err,
                )
                try:
                    cursor.close()
                except Exception:
                    pass
                cursor = conn.cursor(buffered=True)
                continue

            if len(rows) == 0:
                continue

            stats["source_view_count"] += 1
            select_for_view = source_query["sql"]
            view_has_runnable_case = False

            for query_idx in range(final_view_query_count):
                final_query = generate_random_select_from_view(view_name, view_columns)
                select_from_view = final_query["sql"]
                stats["testcase_count"] += 1
                testcase_id = stats["testcase_count"]
                try:
                    cursor.execute(select_from_view)
                    view_results = cursor.fetchall()

                    cte_select1 = select_for_view
                    cte_select2 = replace_all_view_refs(select_from_view, view_name, "CTE")
                    cte_sql = f"WITH CTE AS ({cte_select1}) {cte_select2}"
                    cursor.execute(cte_sql)
                    cte_results = cursor.fetchall()

                    temp_drop_sqls: List[str] = []
                    temp_create_sqls: List[str] = []

                    ref_count = count_view_refs(select_from_view, view_name)

                    cleanup_names = ["temp_t"] + [f"temp_t_{i}" for i in range(max(2, ref_count + 1))]
                    temp_drop_sqls = [f"DROP TEMPORARY TABLE IF EXISTS {name}" for name in cleanup_names]
                    for s in temp_drop_sqls:
                        cursor.execute(s)

                    temp_compare_enabled = True
                    temp_select = ""
                    temp_results: List[Tuple[Any, ...]] = []

                    if ref_count >= 2:
                        temp_compare_enabled = False
                        temp_create_sqls = []
                        temp_select = (
                            f"-- TEMPT skipped: final query references view "
                            f"{ref_count} times; MySQL temporary table does not support reopen/multiple references"
                        )
                        temp_results = []

                    else:
                        temp_create = f"CREATE TEMPORARY TABLE temp_t AS {select_for_view}"
                        temp_create_sqls = [temp_create]

                        for s in temp_create_sqls:
                            cursor.execute(s)

                        temp_select = replace_all_view_refs(select_from_view, view_name, "temp_t")
                        cursor.execute(temp_select)
                        temp_results = cursor.fetchall()



                    v = rows_to_counter(view_results)
                    c = rows_to_counter(cte_results)
                    t = rows_to_counter(temp_results)

                    view_counter = rows_to_counter(view_results)
                    cte_counter = rows_to_counter(cte_results)

                    if not temp_compare_enabled:
                        if view_counter == cte_counter:
                            stats["skip_temp_view_cte_equal_count"] += 1
                            add_pair_stat(stats, source_query, final_query, "consistent")
                            print(
                                f"VIEW = CTE | TEMPT skipped(ref_count={ref_count}) | "
                                f"case={testcase_id} | {db_num}_{successful_views}_{query_idx}"
                            )
                        else:
                            stats["skip_temp_view_cte_diff_count"] += 1
                            add_pair_stat(stats, source_query, final_query, "inconsistent")
                            print(
                                f"VIEW != CTE | TEMPT skipped(ref_count={ref_count}) | "
                                f"case={testcase_id} | {db_num}_{successful_views}_{query_idx}"
                            )

                            write_inconsistency_log(
                                path=f"./log/VIEW-CTE-SKIP-TEMPT/{db_name}_{successful_views}_{query_idx}.txt",
                                env_snapshot=env_snapshot,
                                create_table_sql=create_table_sql,
                                insert_sqls=insert_sqls,
                                source_query=source_query,
                                create_view_sql=create_view_sql,
                                final_query=final_query,
                                select_for_view=select_for_view,
                                select_from_view=select_from_view,
                                cte_sql=cte_sql,
                                temp_drop_sqls=temp_drop_sqls,
                                temp_create_sqls=temp_create_sqls,
                                temp_select=temp_select,
                                view_results=view_results,
                                cte_results=cte_results,
                                temp_results=temp_results,
                                testcase_id=testcase_id,
                                db_num=db_num,
                                successful_view_idx=successful_views,
                                query_idx=query_idx,
                            )

                        view_has_runnable_case = True
                        continue

                    if v == c == t:
                        stats["consistent_count"] += 1
                        add_pair_stat(stats, source_query, final_query, "consistent")
                        print(f"VIEW = CTE = TEMPT | case={testcase_id} | {db_num}_{successful_views}_{query_idx}")

                    elif v == t and v != c:
                        stats["view_temp_cte_count"] += 1
                        add_pair_stat(stats, source_query, final_query, "inconsistent")
                        print(f"VIEW = TEMPT != CTE | case={testcase_id} | {db_num}_{successful_views}_{query_idx}")
                        write_inconsistency_log(
                            path=f"./log/VIEW_TEMPT-CTE/{db_name}_{successful_views}_{query_idx}.txt",
                            env_snapshot=env_snapshot,
                            create_table_sql=create_table_sql,
                            insert_sqls=insert_sqls,
                            source_query=source_query,
                            create_view_sql=create_view_sql,
                            final_query=final_query,
                            select_for_view=select_for_view,
                            select_from_view=select_from_view,
                            cte_sql=cte_sql,
                            temp_drop_sqls=temp_drop_sqls,
                            temp_create_sqls=temp_create_sqls,
                            temp_select=temp_select,
                            view_results=view_results,
                            cte_results=cte_results,
                            temp_results=temp_results,
                            testcase_id=testcase_id,
                            db_num=db_num,
                            successful_view_idx=successful_views,
                            query_idx=query_idx,
                        )

                    elif v == c and v != t:
                        stats["view_cte_temp_count"] += 1
                        add_pair_stat(stats, source_query, final_query, "inconsistent")
                        print(f"VIEW = CTE != TEMPT | case={testcase_id} | {db_num}_{successful_views}_{query_idx}")
                        write_inconsistency_log(
                            path=f"./log/VIEW_CTE-TEMPT/{db_name}_{successful_views}_{query_idx}.txt",
                            env_snapshot=env_snapshot,
                            create_table_sql=create_table_sql,
                            insert_sqls=insert_sqls,
                            source_query=source_query,
                            create_view_sql=create_view_sql,
                            final_query=final_query,
                            select_for_view=select_for_view,
                            select_from_view=select_from_view,
                            cte_sql=cte_sql,
                            temp_drop_sqls=temp_drop_sqls,
                            temp_create_sqls=temp_create_sqls,
                            temp_select=temp_select,
                            view_results=view_results,
                            cte_results=cte_results,
                            temp_results=temp_results,
                            testcase_id=testcase_id,
                            db_num=db_num,
                            successful_view_idx=successful_views,
                            query_idx=query_idx,
                        )

                    elif c == t and v != c:
                        stats["cte_temp_view_count"] += 1
                        add_pair_stat(stats, source_query, final_query, "inconsistent")
                        print(f"CTE = TEMPT != VIEW | case={testcase_id} | {db_num}_{successful_views}_{query_idx}")
                        write_inconsistency_log(
                            path=f"./log/CTE_TEMPT-VIEW/{db_name}_{successful_views}_{query_idx}.txt",
                            env_snapshot=env_snapshot,
                            create_table_sql=create_table_sql,
                            insert_sqls=insert_sqls,
                            source_query=source_query,
                            create_view_sql=create_view_sql,
                            final_query=final_query,
                            select_for_view=select_for_view,
                            select_from_view=select_from_view,
                            cte_sql=cte_sql,
                            temp_drop_sqls=temp_drop_sqls,
                            temp_create_sqls=temp_create_sqls,
                            temp_select=temp_select,
                            view_results=view_results,
                            cte_results=cte_results,
                            temp_results=temp_results,
                            testcase_id=testcase_id,
                            db_num=db_num,
                            successful_view_idx=successful_views,
                            query_idx=query_idx,
                        )

                    else:
                        stats["all_diff_count"] += 1
                        add_pair_stat(stats, source_query, final_query, "inconsistent")
                        print(f"VIEW != CTE != TEMPT | case={testcase_id} | {db_num}_{successful_views}_{query_idx}")
                        write_inconsistency_log(
                            path=f"./log/VIEW-CTE-TEMPT/{db_name}_{successful_views}_{query_idx}.txt",
                            env_snapshot=env_snapshot,
                            create_table_sql=create_table_sql,
                            insert_sqls=insert_sqls,
                            source_query=source_query,
                            create_view_sql=create_view_sql,
                            final_query=final_query,
                            select_for_view=select_for_view,
                            select_from_view=select_from_view,
                            cte_sql=cte_sql,
                            temp_drop_sqls=temp_drop_sqls,
                            temp_create_sqls=temp_create_sqls,
                            temp_select=temp_select,
                            view_results=view_results,
                            cte_results=cte_results,
                            temp_results=temp_results,
                            testcase_id=testcase_id,
                            db_num=db_num,
                            successful_view_idx=successful_views,
                            query_idx=query_idx,
                        )

                    view_has_runnable_case = True




                except mysql.connector.Error as err:
                    cleanup_cursor_state(conn, cursor)
                    error_seq += 1
                    error_case_count += 1
                    stats["error_count"] += 1
                    add_pair_stat(stats, source_query, final_query, "error")
                    write_error_log(
                        path=f"./log/ERROR/{db_name}_fail_{error_seq}.txt",
                        env_snapshot=env_snapshot,
                        create_table_sql=create_table_sql,
                        insert_sqls=insert_sqls,
                        source_query=source_query,
                        create_view_sql=create_view_sql,
                        final_query=final_query,
                        err=err,
                    )
                    log_failed_query(
                        create_table_sql=create_table_sql,
                        source_query=source_query,
                        create_view_sql=create_view_sql,
                        final_query=final_query,
                        err=err,
                    )
                    try:
                        cursor.close()
                    except Exception:
                        pass
                    cursor = conn.cursor(buffered=True)
                    continue

                except Exception as err:
                    cleanup_cursor_state(conn, cursor)
                    error_seq += 1
                    error_case_count += 1
                    stats["error_count"] += 1
                    add_pair_stat(stats, source_query, final_query, "error")
                    write_error_log(
                        path=f"./log/ERROR/{db_name}_fail_{error_seq}.txt",
                        env_snapshot=env_snapshot,
                        create_table_sql=create_table_sql,
                        insert_sqls=insert_sqls,
                        source_query=source_query,
                        create_view_sql=create_view_sql,
                        final_query=final_query,
                        err=err,
                    )
                    log_failed_query(
                        create_table_sql=create_table_sql,
                        source_query=source_query,
                        create_view_sql=create_view_sql,
                        final_query=final_query,
                        err=err,
                    )
                    try:
                        cursor.close()
                    except Exception:
                        pass
                    cursor = conn.cursor(buffered=True)
                    continue

            if view_has_runnable_case:
                successful_views += 1

        if successful_views < non_empty_view_target:
            print(f"database{db_num}: max test, success num ={successful_views}")


    except mysql.connector.Error as err:
        cleanup_cursor_state(conn, cursor)
        error_case_count += 1
        stats["error_count"] += 1
        write_error_log(
            path=f"./log/ERROR/{db_name}_outer_fail.txt",
            env_snapshot=env_snapshot,
            create_table_sql=create_table_sql,
            insert_sqls=insert_sqls,
            source_query=source_query,
            create_view_sql=create_view_sql,
            final_query=final_query,
            err=err,
        )
        log_failed_query(
            create_table_sql=create_table_sql,
            source_query=source_query,
            create_view_sql=create_view_sql,
            final_query=final_query,
            err=err,
        )

    except Exception as err:
        cleanup_cursor_state(conn, cursor)
        error_case_count += 1
        stats["error_count"] += 1
        write_error_log(
            path=f"./log/ERROR/{db_name}_outer_fail.txt",
            env_snapshot=env_snapshot,
            create_table_sql=create_table_sql,
            insert_sqls=insert_sqls,
            source_query=source_query,
            create_view_sql=create_view_sql,
            final_query=final_query,
            err=err,
        )
        log_failed_query(
            create_table_sql=create_table_sql,
            source_query=source_query,
            create_view_sql=create_view_sql,
            final_query=final_query,
            err=err,
        )
        print(f"[ERROR_CASE_COUNT] {db_name}: {error_case_count}")
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception as e:
                print(f"close cursor failed: {e}")

        if conn is not None and conn.is_connected():
            try:
                conn.close()
            except Exception as e:
                print(f"close cnn failed: {e}")

        drop_database_with_fresh_conn(db_name, db_config)

    return stats


if __name__ == "__main__":
    total_source_view_count = 0
    total_testcase_count = 0
    total_consistent_count = 0
    total_view_temp_cte_count = 0
    total_view_cte_temp_count = 0
    total_cte_temp_view_count = 0
    total_all_diff_count = 0
    total_error_count = 0
    total_skip_temp_view_cte_equal_count = 0
    total_skip_temp_view_cte_diff_count = 0

    total_pair_stats = init_pair_stats()

    i = 1

    start_time = datetime.datetime.now()
    max_duration = datetime.timedelta(hours=24)
    # max_duration = datetime.timedelta(hours=24)

    while True:
        if datetime.datetime.now() - start_time > max_duration:
            print("24 hours over")
            break
        stats = generate_table_view_and_query(
            db_num=i,
            non_empty_view_target=2,
            final_view_query_count=5,
        )

        total_source_view_count += stats["source_view_count"]
        total_testcase_count += stats["testcase_count"]
        total_consistent_count += stats["consistent_count"]
        total_view_temp_cte_count += stats["view_temp_cte_count"]
        total_view_cte_temp_count += stats["view_cte_temp_count"]
        total_cte_temp_view_count += stats["cte_temp_view_count"]
        total_all_diff_count += stats["all_diff_count"]
        total_error_count += stats["error_count"]
        total_skip_temp_view_cte_equal_count += stats["skip_temp_view_cte_equal_count"]
        total_skip_temp_view_cte_diff_count += stats["skip_temp_view_cte_diff_count"]

        merge_pair_stats(total_pair_stats, stats)
        write_pair_stats_csv("./log/pair_stats_24x24.csv", total_pair_stats)

        print(
            f"[sum] db={i} | "
            f"source_views={total_source_view_count} | "
            f"testcases={total_testcase_count} | "
            f"VIEW=CTE=TEMPT consistent={total_consistent_count} | "
            f"VIEW=CTE consistent TEMPT_SKIP={total_skip_temp_view_cte_equal_count} | "
            f"VIEW!=CTE TEMPT_SKIP={total_skip_temp_view_cte_diff_count} | "
            f"VIEW=TEMPT!=CTE={total_view_temp_cte_count} | "
            f"VIEW=CTE!=TEMPT={total_view_cte_temp_count} | "
            f"CTE=TEMPT!=VIEW={total_cte_temp_view_count} | "
            f"all_diff={total_all_diff_count} | "
            f"error={total_error_count} | "
            f"pair_stats=./log/pair_stats_24x24.csv | "
        )

        i += 1
