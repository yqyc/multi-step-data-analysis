#!/usr/bin/env python3
"""tick.py — 时间闸（零模型请求，预算 900 秒）。

用法：
  date +%s > /app/work/start_time        # 第 0 步写一次
  python3 scripts/tick.py --budget 900 --ratio 0.8
exit 1 = TIME_UP：立即停止模型调用，进入核验 + build。
"""
import argparse
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-file", default="/app/work/start_time")
    ap.add_argument("--budget", type=int, default=900)
    ap.add_argument("--ratio", type=float, default=0.8)
    args = ap.parse_args()
    try:
        start = int(open(args.start_file).read().strip())
    except Exception:
        print(f"WARN: 读不到 {args.start_file}，按未超时处理")
        sys.exit(0)
    used = int(time.time()) - start
    if used >= args.budget * args.ratio:
        print(f"TIME_UP: 已用 {used}s / 预算 {args.budget}s（阈值 {args.ratio:.0%}）——停止模型调用，直接出当前结果")
        sys.exit(1)
    print(f"OK: 已用 {used}s，剩余约 {args.budget - used}s")
    sys.exit(0)


if __name__ == "__main__":
    main()
