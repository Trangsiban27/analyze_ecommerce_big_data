"""Pure Python MapReduce (MR-Py) and Multiprocessing MapReduce (MR-MP) engines for Olist J1-J4."""

from __future__ import annotations

import functools
import itertools
import math
import multiprocessing as mp
import os
import re
import resource
import sys
import tracemalloc
import unicodedata
from typing import Any, Callable, Iterable

BRAZIL_LAT_MIN = -33.75
BRAZIL_LAT_MAX = 5.27
BRAZIL_LNG_MIN = -73.99
BRAZIL_LNG_MAX = -32.39

RATING_GROUP_LOW = "low_1_2"
RATING_GROUP_MID = "mid_3"
RATING_GROUP_HIGH = "high_4_5"

SENTIMENT_KEEP_WORDS: frozenset[str] = frozenset(
    {
        "nao",
        "nem",
        "nunca",
        "jamais",
        "nada",
        "sem",
        "atraso",
        "atrasou",
        "atrasado",
        "atrasada",
        "errado",
        "errada",
        "defeito",
        "veio",
        "entrega",
        "entregue",
        "produto",
        "produtos",
        "otimo",
        "otima",
        "bom",
        "boa",
        "recomendo",
        "recomendado",
        "pessimo",
        "pessima",
        "ruim",
        "horrivel",
        "excelente",
        "perfeito",
        "perfeita",
        "gostei",
        "adorei",
        "amei",
        "rapido",
        "rapida",
        "antes",
        "dentro",
        "prazo",
        "chegou",
        "recebi",
        "ainda",
    }
)

# Neutral Portuguese function words (articles, pronouns, prepositions, conjunctions,
# and neutral auxiliary/copula verbs) of length >= 3; negations and sentiment words
# are intentionally excluded so complaint and praise signals remain intact.
PT_STOPWORDS: frozenset[str] = frozenset(
    {
        "uma",
        "uns",
        "umas",
        "com",
        "para",
        "pra",
        "pro",
        "por",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "dos",
        "das",
        "nos",
        "nas",
        "num",
        "numa",
        "nuns",
        "numas",
        "aos",
        "dele",
        "dela",
        "deles",
        "delas",
        "neste",
        "nesta",
        "nestes",
        "nestas",
        "nesse",
        "nessa",
        "nesses",
        "nessas",
        "naquele",
        "naquela",
        "naqueles",
        "naquelas",
        "disto",
        "disso",
        "daquilo",
        "nisto",
        "nisso",
        "naquilo",
        "sobre",
        "entre",
        "apos",
        "desde",
        "ate",
        "perante",
        "sob",
        "contra",
        "que",
        "quem",
        "qual",
        "quais",
        "cujo",
        "cuja",
        "cujos",
        "cujas",
        "meu",
        "minha",
        "meus",
        "minhas",
        "teu",
        "tua",
        "teus",
        "tuas",
        "seu",
        "sua",
        "seus",
        "suas",
        "nosso",
        "nossa",
        "nossos",
        "nossas",
        "vosso",
        "vossa",
        "vossos",
        "vossas",
        "ele",
        "ela",
        "eles",
        "elas",
        "mim",
        "comigo",
        "contigo",
        "consigo",
        "conosco",
        "lhe",
        "lhes",
        "este",
        "esta",
        "estes",
        "estas",
        "isto",
        "esse",
        "essa",
        "esses",
        "essas",
        "isso",
        "aquele",
        "aquela",
        "aqueles",
        "aquelas",
        "aquilo",
        "mesmo",
        "mesma",
        "mesmos",
        "mesmas",
        "outro",
        "outra",
        "outros",
        "outras",
        "algum",
        "alguma",
        "alguns",
        "algumas",
        "nenhum",
        "nenhuma",
        "todo",
        "toda",
        "todos",
        "todas",
        "cada",
        "varios",
        "varias",
        "pouco",
        "pouca",
        "poucos",
        "poucas",
        "muito",
        "muita",
        "muitos",
        "muitas",
        "tanto",
        "tanta",
        "tantos",
        "tantas",
        "quanto",
        "quanta",
        "quantos",
        "quantas",
        "como",
        "mas",
        "porem",
        "pois",
        "porque",
        "portanto",
        "entao",
        "assim",
        "quando",
        "onde",
        "enquanto",
        "embora",
        "contudo",
        "todavia",
        "entretanto",
        "logo",
        "tambem",
        "apenas",
        "somente",
        "agora",
        "aqui",
        "ali",
        "mais",
        "ser",
        "sou",
        "somos",
        "sao",
        "era",
        "eram",
        "fui",
        "foi",
        "fomos",
        "foram",
        "fora",
        "for",
        "seja",
        "sejam",
        "fosse",
        "fossem",
        "sido",
        "estar",
        "estou",
        "estamos",
        "estao",
        "estava",
        "estavam",
        "esteve",
        "estive",
        "estiveram",
        "esteja",
        "estejam",
        "estivesse",
        "ter",
        "tenho",
        "tem",
        "temos",
        "teve",
        "tive",
        "tivemos",
        "tiveram",
        "tinha",
        "tinham",
        "teria",
        "teriam",
        "tendo",
        "tido",
        "haver",
        "havia",
        "houve",
        "haviam",
        "haja",
        "fazer",
        "faz",
        "fazem",
        "fez",
        "fiz",
        "fizeram",
        "fazia",
        "vou",
        "vai",
        "vamos",
        "vao",
        "pode",
        "podem",
        "pude",
        "podia",
        "poderia",
        "deve",
        "devem",
        "devia",
        "deveria",
        "ficar",
        "fica",
        "ficou",
        "ficam",
        "dar",
        "dou",
        "deu",
        "deram",
    }
) - SENTIMENT_KEEP_WORDS

_TOKEN_RE = re.compile(r"[a-z]{3,}")


def _build_pt_diacritic_tables() -> tuple[str, str]:
    src_chars: list[str] = []
    dst_chars: list[str] = []
    for cp in (*range(0x0080, 0x0250), *range(0x1E00, 0x1F00)):
        ch = chr(cp)
        if ch != ch.lower():
            continue
        decomposed = unicodedata.normalize("NFKD", ch)
        stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
        if len(stripped) == 1 and "a" <= stripped <= "z":
            src_chars.append(ch)
            dst_chars.append(stripped)
    return "".join(src_chars), "".join(dst_chars)


PT_DIACRITIC_SRC, PT_DIACRITIC_DST = _build_pt_diacritic_tables()
_PT_TRANS = str.maketrans(PT_DIACRITIC_SRC, PT_DIACRITIC_DST)


def normalize_zip_5(value: Any) -> str | None:
    """Normalize a Brazilian zip prefix to a 5-char zero-padded string."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if value.is_integer():
            value = int(value)
    text = str(value).strip()
    if not text:
        return None
    return text.zfill(5)


def clean_trimmed_str(value: Any) -> str | None:
    """Trim a string field, converting empty/null to None."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_finite_float(value: Any) -> float | None:
    """Convert value to a finite Python float, returning None if null/NaN/invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def in_brazil_bounds(lat: Any, lng: Any) -> bool:
    """Return True iff (lat, lng) are finite and inside Brazil's bounding box."""
    lat_f = parse_finite_float(lat)
    lng_f = parse_finite_float(lng)
    if lat_f is None or lng_f is None:
        return False
    return (
        BRAZIL_LAT_MIN <= lat_f <= BRAZIL_LAT_MAX
        and BRAZIL_LNG_MIN <= lng_f <= BRAZIL_LNG_MAX
    )


def normalize_pt_text(text: str | None) -> str:
    """Lowercase and strip Portuguese diacritics deterministically."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text).lower())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.translate(_PT_TRANS)


def tokenize_pt_review(text: str | None) -> list[str]:
    """Normalize Portuguese review text and return filtered tokens (length >= 3)."""
    norm = normalize_pt_text(text)
    if not norm:
        return []
    return [tok for tok in _TOKEN_RE.findall(norm) if tok not in PT_STOPWORDS]


def rating_group_for_score(score: Any) -> str | None:
    """Map numeric review_score into low_1_2 | mid_3 | high_4_5."""
    if score is None or isinstance(score, bool):
        return None
    try:
        score_i = int(score)
    except (TypeError, ValueError):
        return None
    if score_i <= 2:
        return RATING_GROUP_LOW
    if score_i == 3:
        return RATING_GROUP_MID
    return RATING_GROUP_HIGH


# ---------------------------------------------------------------------------
# J1: geolocation_raw -> zip_code_prefix summary
# ---------------------------------------------------------------------------


def j1_extract_dedup_key(
    row: dict[str, Any] | tuple[Any, ...],
) -> tuple[str, float, float, str | None, str | None] | None:
    """Extract normalized, in-bounds (zip5, lat, lng, city, state) key for J1 dedup."""
    if isinstance(row, dict):
        raw_zip = row.get("zip_code_prefix")
        raw_lat = row.get("lat")
        raw_lng = row.get("lng")
        raw_city = row.get("city")
        raw_state = row.get("state")
    else:
        raw_zip, raw_lat, raw_lng, raw_city, raw_state = row[:5]

    zip5 = normalize_zip_5(raw_zip)
    if zip5 is None:
        return None
    lat_f = parse_finite_float(raw_lat)
    lng_f = parse_finite_float(raw_lng)
    if lat_f is None or lng_f is None:
        return None
    if not (
        BRAZIL_LAT_MIN <= lat_f <= BRAZIL_LAT_MAX
        and BRAZIL_LNG_MIN <= lng_f <= BRAZIL_LNG_MAX
    ):
        return None
    city = None if raw_city is None else str(raw_city)
    state = clean_trimmed_str(raw_state)
    return (zip5, lat_f, lng_f, city, state)


def j1_map_to_zip_acc(
    dedup_key: tuple[str, float, float, str | None, str | None],
) -> tuple[str, tuple[int, float, float, float, float, float, float]]:
    """Map a deduplicated J1 coordinate tuple to (zip5, partial_stats_tuple)."""
    zip5, lat_f, lng_f, _, _ = dedup_key
    return (zip5, (1, lat_f, lng_f, lat_f, lat_f, lng_f, lng_f))


def j1_combine_acc(
    a: tuple[int, float, float, float, float, float, float],
    b: tuple[int, float, float, float, float, float, float],
) -> tuple[int, float, float, float, float, float, float]:
    """Associative/commutative combiner for J1 partial accumulators."""
    return (
        a[0] + b[0],
        a[1] + b[1],
        a[2] + b[2],
        a[3] if a[3] <= b[3] else b[3],
        a[4] if a[4] >= b[4] else b[4],
        a[5] if a[5] <= b[5] else b[5],
        a[6] if a[6] >= b[6] else b[6],
    )


def j1_finalize(
    acc_map: dict[str, tuple[int, float, float, float, float, float, float]],
) -> dict[str, dict[str, Any]]:
    """Convert J1 reduced accumulators into canonical result metrics."""
    out: dict[str, dict[str, Any]] = {}
    for zip5, (cnt, sum_lat, sum_lng, min_lat, max_lat, min_lng, max_lng) in acc_map.items():
        out[zip5] = {
            "row_count": int(cnt),
            "sum_lat": float(sum_lat),
            "sum_lng": float(sum_lng),
            "mean_lat": float(sum_lat / cnt),
            "mean_lng": float(sum_lng / cnt),
            "min_lat": float(min_lat),
            "max_lat": float(max_lat),
            "min_lng": float(min_lng),
            "max_lng": float(max_lng),
        }
    return out


def _reduce_dedup_set(
    acc: set[tuple[str, float, float, str | None, str | None]],
    item: tuple[str, float, float, str | None, str | None],
) -> set[tuple[str, float, float, str | None, str | None]]:
    acc.add(item)
    return acc


def _reduce_merge_sets(
    acc: set[Any],
    other: set[Any],
) -> set[Any]:
    acc.update(other)
    return acc


def _reduce_j1_item(
    acc: dict[str, tuple[int, float, float, float, float, float, float]],
    kv: tuple[str, tuple[int, float, float, float, float, float, float]],
) -> dict[str, tuple[int, float, float, float, float, float, float]]:
    k, v = kv
    prev = acc.get(k)
    acc[k] = v if prev is None else j1_combine_acc(prev, v)
    return acc


def run_j1_mr_py(records: Iterable[dict[str, Any] | tuple[Any, ...]]) -> dict[str, dict[str, Any]]:
    """Run J1 via single-process Python map / filter / functools.reduce."""
    dedup_keys: set[tuple[str, float, float, str | None, str | None]] = functools.reduce(
        _reduce_dedup_set,
        filter(None, map(j1_extract_dedup_key, records)),
        set(),
    )
    reduced = functools.reduce(
        _reduce_j1_item,
        map(j1_map_to_zip_acc, dedup_keys),
        {},
    )
    return j1_finalize(reduced)


# ---------------------------------------------------------------------------
# J2: order_features_clean_orders -> (seller_state, customer_state)
# ---------------------------------------------------------------------------


def j2_map_row(
    row: dict[str, Any] | tuple[Any, ...],
) -> tuple[tuple[str, str], tuple[int, int, float, int, int, int, int]] | None:
    """Map one order feature row to ((seller_state, customer_state), accumulator)."""
    if isinstance(row, dict):
        s_state = row.get("seller_state")
        c_state = row.get("customer_state")
        delivery_days = row.get("delivery_days")
        is_late = row.get("is_late")
        low_m1 = row.get("low_score_m1")
    else:
        s_state, c_state, delivery_days, is_late, low_m1 = row[:5]

    seller = clean_trimmed_str(s_state)
    customer = clean_trimmed_str(c_state)
    if seller is None or customer is None:
        return None

    deliv_f = parse_finite_float(delivery_days)
    deliv_cnt = 1 if deliv_f is not None else 0
    deliv_sum = deliv_f if deliv_f is not None else 0.0

    late_elig = 1 if is_late in (0, 1) and not isinstance(is_late, bool) else 0
    late_cnt = 1 if is_late == 1 and not isinstance(is_late, bool) else 0

    rev_cnt = 1 if low_m1 in (0, 1) and not isinstance(low_m1, bool) else 0
    low_cnt = 1 if low_m1 == 1 and not isinstance(low_m1, bool) else 0

    return ((seller, customer), (1, deliv_cnt, deliv_sum, late_elig, late_cnt, rev_cnt, low_cnt))


def j2_combine_acc(
    a: tuple[int, int, float, int, int, int, int],
    b: tuple[int, int, float, int, int, int, int],
) -> tuple[int, int, float, int, int, int, int]:
    """Associative/commutative combiner for J2 partial accumulators."""
    return (
        a[0] + b[0],
        a[1] + b[1],
        a[2] + b[2],
        a[3] + b[3],
        a[4] + b[4],
        a[5] + b[5],
        a[6] + b[6],
    )


def j2_finalize(
    acc_map: dict[tuple[str, str], tuple[int, int, float, int, int, int, int]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Convert J2 reduced accumulators into canonical route metrics."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, (order_cnt, deliv_cnt, sum_deliv, late_elig, late_cnt, rev_cnt, low_cnt) in acc_map.items():
        out[key] = {
            "order_count": int(order_cnt),
            "reviewed_count": int(rev_cnt),
            "sum_delivery_days": float(sum_deliv),
            "late_count": int(late_cnt),
            "low_score_m1_count": int(low_cnt),
            "avg_delivery_days": float(sum_deliv / deliv_cnt) if deliv_cnt > 0 else None,
            "late_rate_pct": float(100.0 * late_cnt / late_elig) if late_elig > 0 else None,
            "low_rate_pct": float(100.0 * low_cnt / rev_cnt) if rev_cnt > 0 else None,
        }
    return out


def _reduce_j2_item(
    acc: dict[tuple[str, str], tuple[int, int, float, int, int, int, int]],
    kv: tuple[tuple[str, str], tuple[int, int, float, int, int, int, int]],
) -> dict[tuple[str, str], tuple[int, int, float, int, int, int, int]]:
    k, v = kv
    prev = acc.get(k)
    acc[k] = v if prev is None else j2_combine_acc(prev, v)
    return acc


def _reduce_merge_j2_dicts(
    acc: dict[tuple[str, str], tuple[int, int, float, int, int, int, int]],
    other: dict[tuple[str, str], tuple[int, int, float, int, int, int, int]],
) -> dict[tuple[str, str], tuple[int, int, float, int, int, int, int]]:
    for k, v in other.items():
        prev = acc.get(k)
        acc[k] = v if prev is None else j2_combine_acc(prev, v)
    return acc


def run_j2_mr_py(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J2 via single-process Python map / filter / functools.reduce."""
    reduced = functools.reduce(
        _reduce_j2_item,
        filter(None, map(j2_map_row, records)),
        {},
    )
    return j2_finalize(reduced)


# ---------------------------------------------------------------------------
# J3: clean_orders.reviews -> (rating_group, word) word counts
# ---------------------------------------------------------------------------


def j3_flatmap_row(
    row: dict[str, Any] | tuple[Any, ...],
) -> list[tuple[tuple[str, str], int]]:
    """Emit ((rating_group, word), 1) pairs from an order doc or flat review row."""
    reviews_iter: list[tuple[Any, Any, Any]] = []
    if isinstance(row, dict):
        if "reviews" in row:
            for rev in row.get("reviews") or ():
                if isinstance(rev, dict):
                    reviews_iter.append(
                        (rev.get("review_score"), rev.get("comment_title"), rev.get("comment_message"))
                    )
        else:
            reviews_iter.append(
                (row.get("review_score"), row.get("comment_title"), row.get("comment_message"))
            )
    else:
        reviews_iter.append((row[0], row[1], row[2]))

    emitted: list[tuple[tuple[str, str], int]] = []
    for score, title, msg in reviews_iter:
        group = rating_group_for_score(score)
        if group is None:
            continue
        combined = f"{title or ''} {msg or ''}"
        for tok in tokenize_pt_review(combined):
            emitted.append(((group, tok), 1))
    return emitted


def _reduce_j3_item(
    acc: dict[tuple[str, str], int],
    kv: tuple[tuple[str, str], int],
) -> dict[tuple[str, str], int]:
    k, v = kv
    acc[k] = acc.get(k, 0) + v
    return acc


def _reduce_merge_j3_dicts(
    acc: dict[tuple[str, str], int],
    other: dict[tuple[str, str], int],
) -> dict[tuple[str, str], int]:
    for k, v in other.items():
        acc[k] = acc.get(k, 0) + v
    return acc


def j3_finalize(acc_map: dict[tuple[str, str], int]) -> dict[tuple[str, str], dict[str, int]]:
    """Convert J3 count map into canonical metric dicts."""
    return {k: {"count": int(v)} for k, v in acc_map.items()}


def run_j3_mr_py(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
) -> dict[tuple[str, str], dict[str, int]]:
    """Run J3 via single-process Python map / flatMap / functools.reduce."""
    pairs = itertools.chain.from_iterable(map(j3_flatmap_row, records))
    reduced = functools.reduce(_reduce_j3_item, pairs, {})
    return j3_finalize(reduced)


# ---------------------------------------------------------------------------
# J4: order_features_clean_orders -> (most_expensive_item_category, order_year_month)
# ---------------------------------------------------------------------------


def j4_map_row(
    row: dict[str, Any] | tuple[Any, ...],
) -> tuple[tuple[str, str], tuple[int, int, int]] | None:
    """Map one order feature row to ((category, year_month), (order_cnt, rev_cnt, low_cnt))."""
    if isinstance(row, dict):
        cat = row.get("most_expensive_item_category")
        ym = row.get("order_year_month")
        low_m1 = row.get("low_score_m1")
    else:
        cat, ym, low_m1 = row[:3]

    category = clean_trimmed_str(cat)
    year_month = clean_trimmed_str(ym)
    if category is None or year_month is None:
        return None

    rev_cnt = 1 if low_m1 in (0, 1) and not isinstance(low_m1, bool) else 0
    low_cnt = 1 if low_m1 == 1 and not isinstance(low_m1, bool) else 0
    return ((category, year_month), (1, rev_cnt, low_cnt))


def j4_combine_acc(
    a: tuple[int, int, int],
    b: tuple[int, int, int],
) -> tuple[int, int, int]:
    """Associative/commutative combiner for J4 partial accumulators."""
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def j4_finalize(
    acc_map: dict[tuple[str, str], tuple[int, int, int]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Convert J4 reduced accumulators into canonical monthly category trend metrics."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, (order_cnt, rev_cnt, low_cnt) in acc_map.items():
        out[key] = {
            "order_count": int(order_cnt),
            "reviewed_count": int(rev_cnt),
            "low_score_m1_count": int(low_cnt),
            "low_rate_pct": float(100.0 * low_cnt / rev_cnt) if rev_cnt > 0 else None,
        }
    return out


def _reduce_j4_item(
    acc: dict[tuple[str, str], tuple[int, int, int]],
    kv: tuple[tuple[str, str], tuple[int, int, int]],
) -> dict[tuple[str, str], tuple[int, int, int]]:
    k, v = kv
    prev = acc.get(k)
    acc[k] = v if prev is None else j4_combine_acc(prev, v)
    return acc


def _reduce_merge_j4_dicts(
    acc: dict[tuple[str, str], tuple[int, int, int]],
    other: dict[tuple[str, str], tuple[int, int, int]],
) -> dict[tuple[str, str], tuple[int, int, int]]:
    for k, v in other.items():
        prev = acc.get(k)
        acc[k] = v if prev is None else j4_combine_acc(prev, v)
    return acc


def run_j4_mr_py(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Run J4 via single-process Python map / filter / functools.reduce."""
    reduced = functools.reduce(
        _reduce_j4_item,
        filter(None, map(j4_map_row, records)),
        {},
    )
    return j4_finalize(reduced)


# ---------------------------------------------------------------------------
# MR-MP: macOS spawn-safe multiprocessing.Pool.map + local combiners
# ---------------------------------------------------------------------------


def _split_chunks(records: list[Any] | tuple[Any, ...], num_chunks: int) -> list[Any]:
    n = len(records)
    if n == 0:
        return []
    k = max(1, min(num_chunks, n))
    chunk_size = (n + k - 1) // k
    return [records[i : i + chunk_size] for i in range(0, n, chunk_size)]


_WORKER_BASE_RSS_BYTES = 0


def _current_maxrss_bytes() -> int:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(rss) if sys.platform == "darwin" else int(rss) * 1024


def _init_mp_worker_rss() -> None:
    global _WORKER_BASE_RSS_BYTES
    _WORKER_BASE_RSS_BYTES = _current_maxrss_bytes()


def _run_with_optional_memory(
    fn: Callable[[Any], Any],
    chunk: Any,
    track_memory: bool,
) -> tuple[Any, tuple[int, int]]:
    out = fn(chunk)
    if not track_memory:
        return out, (0, 0)
    delta = max(0, _current_maxrss_bytes() - _WORKER_BASE_RSS_BYTES)
    return out, (os.getpid(), delta)


def _j1_dedup_chunk(chunk: Any) -> set[tuple[str, float, float, str | None, str | None]]:
    return set(filter(None, map(j1_extract_dedup_key, chunk)))


def _j2_combine_chunk(
    chunk: Any,
) -> dict[tuple[str, str], tuple[int, int, float, int, int, int, int]]:
    local_acc: dict[tuple[str, str], tuple[int, int, float, int, int, int, int]] = {}
    for key, val in filter(None, map(j2_map_row, chunk)):
        prev = local_acc.get(key)
        local_acc[key] = val if prev is None else j2_combine_acc(prev, val)
    return local_acc


def _j3_combine_chunk(chunk: Any) -> dict[tuple[str, str], int]:
    local_acc: dict[tuple[str, str], int] = {}
    for key, val in itertools.chain.from_iterable(map(j3_flatmap_row, chunk)):
        local_acc[key] = local_acc.get(key, 0) + val
    return local_acc


def _j4_combine_chunk(chunk: Any) -> dict[tuple[str, str], tuple[int, int, int]]:
    local_acc: dict[tuple[str, str], tuple[int, int, int]] = {}
    for key, val in filter(None, map(j4_map_row, chunk)):
        prev = local_acc.get(key)
        local_acc[key] = val if prev is None else j4_combine_acc(prev, val)
    return local_acc


def _mp_j1_dedup_worker(
    task: tuple[list[Any] | tuple[Any, ...], bool],
) -> tuple[set[tuple[str, float, float, str | None, str | None]], tuple[int, int]]:
    return _run_with_optional_memory(_j1_dedup_chunk, task[0], task[1])


def _mp_j2_worker(
    task: tuple[list[Any] | tuple[Any, ...], bool],
) -> tuple[dict[tuple[str, str], tuple[int, int, float, int, int, int, int]], tuple[int, int]]:
    return _run_with_optional_memory(_j2_combine_chunk, task[0], task[1])


def _mp_j3_worker(
    task: tuple[list[Any] | tuple[Any, ...], bool],
) -> tuple[dict[tuple[str, str], int], tuple[int, int]]:
    return _run_with_optional_memory(_j3_combine_chunk, task[0], task[1])


def _mp_j4_worker(
    task: tuple[list[Any] | tuple[Any, ...], bool],
) -> tuple[dict[tuple[str, str], tuple[int, int, int]], tuple[int, int]]:
    return _run_with_optional_memory(_j4_combine_chunk, task[0], task[1])


def _materialize_seq(records: Iterable[Any]) -> list[Any] | tuple[Any, ...]:
    return records if isinstance(records, (list, tuple)) else list(records)


def _aggregate_worker_rss_peaks(outputs: list[tuple[Any, tuple[int, int]]]) -> int:
    per_pid_peak: dict[int, int] = {}
    for _, (pid, delta) in outputs:
        if delta > per_pid_peak.get(pid, 0):
            per_pid_peak[pid] = delta
    return sum(per_pid_peak.values())


def run_j1_mr_mp(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
    workers: int = 4,
    track_memory: bool = False,
) -> dict[str, dict[str, Any]] | tuple[dict[str, dict[str, Any]], int]:
    """Run J1 via spawn-safe multiprocessing Pool.map + local dedup combiners + functools.reduce."""
    if workers < 1:
        raise ValueError("workers must be >= 1")
    seq = _materialize_seq(records)
    if not seq:
        empty: dict[str, dict[str, Any]] = {}
        return (empty, 0) if track_memory else empty

    chunks = _split_chunks(seq, workers * 2 if workers > 1 else 1)
    ctx = mp.get_context("spawn")
    init_fn = _init_mp_worker_rss if track_memory else None
    with ctx.Pool(processes=workers, initializer=init_fn) as pool:
        dedup_outputs = pool.map(_mp_j1_dedup_worker, [(c, track_memory) for c in chunks])
    dedup_sets = [item[0] for item in dedup_outputs]
    worker_peak = _aggregate_worker_rss_peaks(dedup_outputs) if track_memory else 0
    merged_dedup = functools.reduce(_reduce_merge_sets, dedup_sets, set())
    reduced = functools.reduce(_reduce_j1_item, map(j1_map_to_zip_acc, merged_dedup), {})
    result = j1_finalize(reduced)
    return (result, worker_peak) if track_memory else result


def _run_single_stage_mr_mp(
    records: Iterable[Any],
    worker_fn: Callable[[tuple[Any, bool]], tuple[dict[Any, Any], tuple[int, int]]],
    merge_fn: Callable[[dict[Any, Any], dict[Any, Any]], dict[Any, Any]],
    finalize_fn: Callable[[dict[Any, Any]], dict[Any, Any]],
    workers: int,
    track_memory: bool,
) -> dict[Any, Any] | tuple[dict[Any, Any], int]:
    if workers < 1:
        raise ValueError("workers must be >= 1")
    seq = _materialize_seq(records)
    if not seq:
        empty: dict[Any, Any] = {}
        return (empty, 0) if track_memory else empty

    chunks = _split_chunks(seq, workers * 2 if workers > 1 else 1)
    ctx = mp.get_context("spawn")
    init_fn = _init_mp_worker_rss if track_memory else None
    with ctx.Pool(processes=workers, initializer=init_fn) as pool:
        outputs = pool.map(worker_fn, [(c, track_memory) for c in chunks])
    partial_dicts = [item[0] for item in outputs]
    worker_peak = _aggregate_worker_rss_peaks(outputs) if track_memory else 0
    merged = functools.reduce(merge_fn, partial_dicts, {})
    result = finalize_fn(merged)
    return (result, worker_peak) if track_memory else result


def run_j2_mr_mp(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
    workers: int = 4,
    track_memory: bool = False,
) -> dict[tuple[str, str], dict[str, Any]] | tuple[dict[tuple[str, str], dict[str, Any]], int]:
    """Run J2 via spawn-safe multiprocessing Pool.map + local combiners + functools.reduce."""
    return _run_single_stage_mr_mp(
        records, _mp_j2_worker, _reduce_merge_j2_dicts, j2_finalize, workers, track_memory
    )


def run_j3_mr_mp(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
    workers: int = 4,
    track_memory: bool = False,
) -> dict[tuple[str, str], dict[str, int]] | tuple[dict[tuple[str, str], dict[str, int]], int]:
    """Run J3 via spawn-safe multiprocessing Pool.map + local combiners + functools.reduce."""
    return _run_single_stage_mr_mp(
        records, _mp_j3_worker, _reduce_merge_j3_dicts, j3_finalize, workers, track_memory
    )


def run_j4_mr_mp(
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
    workers: int = 4,
    track_memory: bool = False,
) -> dict[tuple[str, str], dict[str, Any]] | tuple[dict[tuple[str, str], dict[str, Any]], int]:
    """Run J4 via spawn-safe multiprocessing Pool.map + local combiners + functools.reduce."""
    return _run_single_stage_mr_mp(
        records, _mp_j4_worker, _reduce_merge_j4_dicts, j4_finalize, workers, track_memory
    )


_MR_PY_RUNNERS = {
    "J1": run_j1_mr_py,
    "J2": run_j2_mr_py,
    "J3": run_j3_mr_py,
    "J4": run_j4_mr_py,
}

_MR_MP_RUNNERS = {
    "J1": run_j1_mr_mp,
    "J2": run_j2_mr_mp,
    "J3": run_j3_mr_mp,
    "J4": run_j4_mr_mp,
}


def run_mr_py(job: str, records: Iterable[dict[str, Any] | tuple[Any, ...]]) -> dict[Any, dict[str, Any]]:
    """Dispatch a single-process MR-Py job by name ('J1'..'J4')."""
    key = job.upper()
    if key not in _MR_PY_RUNNERS:
        raise ValueError(f"Unsupported MapReduce job: {job!r}. Expected J1..J4.")
    return _MR_PY_RUNNERS[key](records)


def run_mr_mp(
    job: str,
    records: Iterable[dict[str, Any] | tuple[Any, ...]],
    workers: int = 4,
    track_memory: bool = False,
) -> dict[Any, dict[str, Any]] | tuple[dict[Any, dict[str, Any]], int]:
    """Dispatch a multiprocessing MR-MP job by name ('J1'..'J4')."""
    key = job.upper()
    if key not in _MR_MP_RUNNERS:
        raise ValueError(f"Unsupported MapReduce job: {job!r}. Expected J1..J4.")
    return _MR_MP_RUNNERS[key](records, workers=workers, track_memory=track_memory)
