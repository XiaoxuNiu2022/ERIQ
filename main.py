"""Run one of the four original ERIQ database test scripts."""

import argparse
import importlib.util
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Dict, Iterator, Optional, Sequence, Tuple


PROJECT_DIR = Path(__file__).resolve().parent
DATABASE_DIR = PROJECT_DIR / "db"

# database name: (script filename, original starting database number)
DATABASES: Dict[str, Tuple[str, int]] = {
    "mysql": ("mysql.py", 0),
    "mariadb": ("mariadb.py", 0),
    "percona": ("percona.py", 1),
    "oceanbase": ("oceanbase.py", 1),
}

STAT_FIELDS = (
    "source_view_count",
    "testcase_count",
    "consistent_count",
    "view_temp_cte_count",
    "view_cte_temp_count",
    "cte_temp_view_count",
    "all_diff_count",
    "error_count",
    "skip_temp_view_cte_equal_count",
    "skip_temp_view_cte_diff_count",
)


@contextmanager
def working_directory(path: Path) -> Iterator[None]:
    """Temporarily place the original script's relative logs under path."""
    previous = Path.cwd()
    path.mkdir(parents=True, exist_ok=True)
    os.chdir(str(path))
    try:
        yield
    finally:
        os.chdir(str(previous))


def load_database_script(database: str, source_path: Path) -> ModuleType:
    """Import a script without executing its own __main__ 24-hour loop."""
    module_name = "_eriq_{}_{}".format(database, os.getpid())
    spec = importlib.util.spec_from_file_location(module_name, str(source_path))
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load script: {}".format(source_path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def run_database(
    database: str,
    iterations: Optional[int],
    hours: Optional[float],
    output_dir: Path,
) -> None:
    filename, db_index = DATABASES[database]
    source_path = DATABASE_DIR / filename
    if not source_path.is_file():
        raise FileNotFoundError("database script not found: {}".format(source_path))

    output_dir = output_dir.resolve()
    with working_directory(output_dir):
        module = load_database_script(database, source_path)
        totals = {name: 0 for name in STAT_FIELDS}
        total_pair_stats = module.init_pair_stats()
        completed = 0
        started = time.monotonic()
        deadline = None if hours is None else started + hours * 3600.0

        while True:
            if iterations is not None and completed >= iterations:
                break
            if deadline is not None and time.monotonic() >= deadline:
                break

            stats = module.generate_table_view_and_query(
                db_num=db_index,
                non_empty_view_target=2,
                final_view_query_count=5,
            )
            for field in STAT_FIELDS:
                totals[field] += int(stats.get(field, 0))
            module.merge_pair_stats(total_pair_stats, stats)
            module.write_pair_stats_csv("./log/pair_stats_24x24.csv", total_pair_stats)

            completed += 1
            print(
                "[sum:{database}] db={db} | source_views={source_view_count} | "
                "testcases={testcase_count} | VIEW=CTE=TEMPT consistent={consistent_count} | "
                "VIEW=CTE consistent TEMPT_SKIP={skip_temp_view_cte_equal_count} | "
                "VIEW!=CTE TEMPT_SKIP={skip_temp_view_cte_diff_count} | "
                "VIEW=TEMPT!=CTE={view_temp_cte_count} | "
                "VIEW=CTE!=TEMPT={view_cte_temp_count} | "
                "CTE=TEMPT!=VIEW={cte_temp_view_count} | all_diff={all_diff_count} | "
                "error={error_count}".format(database=database, db=db_index, **totals),
                flush=True,
            )
            db_index += 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one ERIQ database test script.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run", help="run one database")
    run.add_argument("database", choices=DATABASES.keys())
    limit = run.add_mutually_exclusive_group()
    limit.add_argument("--iterations", type=int, help="number of runs (default: 1)")
    limit.add_argument("--hours", type=float, help="run for the specified number of hours")
    run.add_argument("--output", default="results", help="output directory (default: ./results)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    iterations = 1 if args.iterations is None and args.hours is None else args.iterations

    if iterations is not None and iterations <= 0:
        parser.error("--iterations must be greater than zero")
    if args.hours is not None and args.hours <= 0:
        parser.error("--hours must be greater than zero")

    output_root = Path(args.output).expanduser()
    if not output_root.is_absolute():
        output_root = PROJECT_DIR / output_root
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output_dir = output_root / run_id / args.database

    print("source: {}".format(DATABASE_DIR / DATABASES[args.database][0]))
    print("output: {}".format(output_dir))
    try:
        run_database(args.database, iterations, args.hours, output_dir)
    except ModuleNotFoundError as exc:
        if exc.name == "mysql" or (exc.name and exc.name.startswith("mysql.")):
            parser.error("mysql.connector is not installed; run: python -m pip install -r requirements.txt")
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
