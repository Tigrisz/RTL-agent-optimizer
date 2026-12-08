#!/usr/bin/env bash
# 跑全组测试。
# A/D 的测试在 tests/ 根目录；B 的在 tests/verification/ 子目录，
# 该目录没有 __init__.py（测试里用的是 from test_support import ...），
# 所以 unittest discover 不会递归进去，必须单独跑一遍。
set -e
cd "$(dirname "$0")"
if [ -f tools.env ]; then
  set -a
  # shellcheck disable=SC1091
  source tools.env
  set +a
fi

echo "== tests/ =="
PYTHONPATH=. python3 -m unittest discover -s tests -v

echo
echo "== tests/verification/ =="
PYTHONPATH=. python3 -m unittest discover -s tests/verification -p 'test_*.py' -v
